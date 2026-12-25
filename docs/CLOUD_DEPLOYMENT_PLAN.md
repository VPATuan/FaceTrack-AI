# Cloud Task 6 · Đánh giá triển khai FaceTrack AI

Baseline `ffe54b0`, nhánh `feature/cloud-deployment`. Kết luận **B. Có thể triển khai Docker nhưng Cloud Free cần thử nghiệm thêm.** Ưu tiên Docker Local trên máy hiện có. Render Free không đáp ứng yêu cầu lưu SQLite bền vững và có rủi ro RAM cao. Chưa xác định được dịch vụ cloud chạy Docker phù hợp đồng thời với ngân sách 0 đồng, không cần thẻ và lưu trữ bền vững.

## Kiến trúc và tương thích Linux

| Thành phần | Hiện trạng và tác động triển khai |
| --- | --- |
| Flask và WSGI | `facetrack/__init__.py:create_app` đăng ký Blueprint, SQLAlchemy, Flask-Migrate, Flask-Login, CSRF và dịch vụ AI. `wsgi.py` xuất factory qua import. `python -m facetrack.serve` dùng Waitress sáu luồng, 64 kết nối, loopback 8081 Local hoặc 8080 Ngrok/Tunnel, yêu cầu SQLite tồn tại và WAL. Container cần điểm vào riêng vì loopback bên trong container không nhận lưu lượng qua port mapping và launcher hiện tại giới hạn SQLite. |
| Phụ thuộc | `requirements.txt` ghim Flask 3.1.3, Werkzeug 3.1.9, Flask-SQLAlchemy 3.1.1, Flask-Migrate 4.1.0, Flask-Login 0.6.3, Flask-WTF 1.2.2, Waitress 3.0.2, python-dotenv 1.2.2, tzdata 2025.3, openpyxl 3.1.5. `requirements-ai.txt` ghim torch 2.6.0+cpu, torchvision 0.21.0+cpu, facenet-pytorch 2.5.3, NumPy 1.26.4, opencv-python-headless 4.11.0.86, Pillow 11.3.0. |
| AI | `facetrack/ai/desktop_adapter.py` dùng `detector/face_detector.py` (MTCNN, mặt tối thiểu 40 px) và kế thừa tiền xử lý từ `recognizer/face_recognizer.py` (BGR→RGB, 160×160). Adapter tải InceptionResnetV1/VGGFace2 trên CPU, kiểm SHA-256, dùng `weights_only=True`, xuất vector 512 chiều. MTCNN chạy CPU với cấu hình hiện tại. Dịch vụ tải lười, giới hạn Torch tối đa bốn luồng, một suy luận mỗi process, cạnh tranh trả AI_BUSY. Checkpoint mặc định ở `instance/torch/checkpoints/20180402-114759-vggface2.pt` hoặc `FACE_CHECKPOINT`. |
| Desktop và Windows | Batch files gọi `scripts/startup.ps1` qua Windows PowerShell. INSTALL chuẩn bị venv, nâng migration và tạo chủ hệ thống. START chạy Ngrok, START_LOCAL chạy loopback, STOP quản lý tiến trình đã khởi động. Các launcher dùng đường dẫn Windows, `.venv-web/Scripts` và công cụ tunnel riêng. Linux dùng Python trong image và entrypoint riêng. Web cần các module detector/recognizer nêu trên. UI desktop, main.py, collector, cam, webcam server và thư mục ảnh desktop không cần cho web. |
| DB và session | SQLite mặc định tương đối với Flask instance, bật khóa ngoại, busy timeout 5 giây và WAL qua launcher. Alembic trong `migrations/`, head baseline `b2406e21c39a`. Flask-Login dùng cookie phiên và kiểm tra phiên hiện hành trong DB, không Remember Me. Mutation kiểm tra lại quyền/phiên sau AI. Draft đăng ký và trạng thái xác nhận trạm nằm trong RAM theo process, mất khi restart. Dùng một process và nhiều luồng. |
| Camera | `getUserMedia` chạy trong trình duyệt, localhost hoặc HTTPS. Ảnh gửi cùng origin, backend giải mã, xác thực và xử lý giới hạn kích thước. Không gắn thiết bị webcam vào container. Giữ thu đủ 20 ảnh, ngưỡng hiện hành và xác nhận ba khung mặc định. |
| Biến môi trường | `SECRET_KEY`, `DATABASE_URL`, `FACE_CHECKPOINT`, `FACETRACK_ENV`, `FACETRACK_TUNNEL_HOST`, `FACETRACK_LEGACY_EMPLOYEE_MODE`, `AUTO_ENROLL_INTERVAL_MS`, `STATION_PREVIEW_FPS`, `STATION_INTERVAL_MS`, `STATION_FRAME_WIDTH`, `STATION_FRAME_HEIGHT`, `STATION_CONFIRM_FRAMES`, `STATION_COOLDOWN_MS`. Giữ mặc định nghiệp vụ. `PORT` là đề xuất cho entrypoint cloud. Biến thật cấp lúc chạy, giữ SECRET_KEY ổn định qua restart, không đưa vào build. |

## Benchmark

Windows native, `D:\DA1\.venv-web\Scripts\python.exe`, Python 3.11.9, `pip check` đạt. Torch 2.6.0+cpu, CUDA unavailable, 4 Torch threads, 20 CPU logic trên máy. Dùng checkpoint đã chuẩn bị, ảnh PNG nhiễu tổng hợp 640×480 và crop nhiễu 160×160. Không dùng ảnh, embedding hoặc DB thật để chạy test. RAM là Windows working set theo tiến trình, peak lấy từ hệ điều hành. CPU biểu thị số lõi logic tương đương (CPU time / wall time). Các số Windows không tương đương trực tiếp với memory cgroup Linux.

| Phép đo | Số lần | Trung vị / lớn nhất | CPU lõi tương đương | RSS / peak tại mốc |
| --- | ---: | ---: | ---: | ---: |
| Tạo Flask app, DB bộ nhớ, trước khi tải AI | 1 | 844 ms | 0,61 | 83,5 / 108,4 MiB |
| Tải model lần đầu, gồm import runtime AI và xác minh checkpoint | 1 | 9,784 s | 0,50 | 527,1 / 527,1 MiB |
| Chờ sau tải | 3 s | — | 0,00 | 527,1 / 527,1 MiB |
| MTCNN landmarks, ảnh không có mặt | 25 | 40,4 / 170,4 ms | 1,51 | 448,0 / 535,8 MiB |
| Embedding đơn, crop tổng hợp | 25 | 101,0 / 141,6 ms | 1,85 | 443,8 / 535,8 MiB |
| Embedding batch 4, crop tổng hợp | 5 | 248,0 / 275,0 ms | 1,85 | 475,9 / 535,8 MiB |
| Nhận diện nhánh NO_FACE, gồm decode PNG và MTCNN | 25 | 41,6 / 84,2 ms | 1,51 | — |
| Đối sánh 100 vector tổng hợp, tách decode và inference | 100 | 1,35 / 4,36 ms | 0,84 | — |
| 20 ảnh tổng hợp khác pixel, 5 batch đều trả NO_FACE | 3 | 796,7 / 875,0 ms | 1,59 | — |

Test tích hợp `test_new_automatic_profile_is_used_by_station_and_manual_fallback` đạt trên SQLite tạm. Qua Flask test client, năm POST batch nhận đủ 20 mẫu giả lập hết khoảng 70,4 ms cộng dồn, có ghi DB ở batch cuối. Ba POST tự động lần lượt 24,67 / 21,02 / 45,32 ms, tổng 91,01 ms và trả 201 ở khung thứ ba. Quét thủ công lặp 22,99 ms, giữ mốc điểm danh đầu. Các số này bỏ qua suy luận AI thật, đường truyền, nhịp gửi khung và thời gian thu từ webcam. Chưa đo độ trễ đường thành công với MTCNN và embedding cùng hoạt động trên 20 ảnh hợp lệ hoặc ba khung hợp lệ. Nhánh NO_FACE có thể kết thúc sớm hơn ảnh có mặt. Hai lần chạy đầu cần sửa phép đo phụ do dùng stream rỗng ở phép đối sánh và sai tên lớp test; kết quả ở đây lấy từ các phép đo đã chạy thành công.

VGGFace2 111.898.327 byte, MTCNN 1.990.986 byte, tổng payload trọng số khoảng 108,6 MiB. Đo metadata tệp SQLite mặc định thấy 192.512 byte DB + 407.912 byte WAL + 32.768 byte SHM tại thời điểm kiểm tra. SQLite trắng trong thư mục tạm cũng có DB 192.512 byte sau khi migrate đến `b2406e21c39a`, integrity check OK, 0 vi phạm khóa ngoại. Kích thước DB là ảnh chụp tại thời điểm đo. Đề xuất khởi điểm **2 vCPU, 2 GiB RAM** cho container local và dùng 1,5 GiB làm mốc so sánh tải tuần tự. Chưa có số đo kích thước image ứng dụng, disk lúc build hoặc giới hạn RAM Linux tối thiểu.

Docker Engine xác minh bằng truy vấn chỉ đọc có quyền nâng cao. Kết quả 29.10.2, Linux x86_64, 20 CPU, 8.172.437.504 byte RAM. Phiên sandbox mặc định bị từ chối named pipe. NVIDIA runtime theo môi trường người dùng xác nhận. Các phép đo ở đây dùng CPU.

Image nền `python:3.11-slim-bookworm` dùng để thử, digest `sha256:239247b4474bd06f64928957080b8b3f0e6b889288c1d1c9cbe77ad489628254`. Docker báo 195.147.376 byte cho image nền. Kích thước này chưa gồm dependency ứng dụng và không biểu thị dung lượng pull qua mạng.

### Linux container CPU-only

Container tạm `--rm` trên Docker Desktop, Python 3.11.18, 2 CPU, 1.536 MiB RAM, không swap bổ sung, `OMP_NUM_THREADS=2`, checkpoint và mã mount chỉ đọc. Cài hai manifest trong container, `pip check` đạt, Torch 2.6.0+cpu, CUDA unavailable. Dữ liệu ảnh nhiễu tương đương benchmark Windows. Không dùng Dockerfile dự án và không mở cổng.

| Phép đo | Số lần | Trung vị / lớn nhất | CPU lõi tương đương | Peak RSS tiến trình |
| --- | ---: | ---: | ---: | ---: |
| Factory | 1 | 1.257 ms | 0,41 | 96,9 MiB |
| Tải AI | 1 | 6.523 ms | 0,58 | 572,3 MiB |
| Chờ 3 giây | 1 | — | 0,00 | 572,3 MiB |
| MTCNN landmarks, ảnh không có mặt | 25 | 22,2 / 36,2 ms | 2,01 | 572,3 MiB |
| Embedding đơn | 25 | 55,6 / 81,5 ms | 1,99 | 572,3 MiB |
| Embedding batch 4 | 5 | 160,5 / 184,6 ms | 2,00 | 572,3 MiB |
| Nhận diện nhánh NO_FACE | 25 | 28,5 / 47,5 ms | 1,99 | 572,3 MiB |

Peak cgroup 1.536 MiB đã xuất hiện trước lúc tải model, vì cài wheel và chạy Python cùng cgroup. `memory.current` khoảng 1.189,6 MiB sau factory, 1.486,8 MiB ngay sau tải và 1.486,4 MiB khi chờ. Các số này gồm cache và khoản bộ nhớ của cgroup. Cần đo lại từ image đã cài sẵn gói để xác định peak cgroup riêng của runtime. RSS tiến trình benchmark đạt 572,3 MiB khi tải AI, vượt RAM Render Free trong cấu hình thử. Chưa thử trực tiếp giới hạn Render hay tải đồng thời, chưa đo nhận diện thành công trên Linux.

## Khả thi và chi phí

| Lựa chọn | Tài nguyên và vòng đời | Kết luận |
| --- | --- | --- |
| Docker Local | CPU và RAM lấy từ Docker Desktop. Lưu DB và model bằng volume, HTTPS qua tunnel hiện có nếu cần truy cập từ xa, dùng loopback cho localhost. Dung lượng image, thời gian build, timeout và băng thông phụ thuộc máy, mạng và cấu hình proxy. Không có cơ chế sleep theo dịch vụ cloud. | Ưu tiên. 0 đồng phí dịch vụ bổ sung trên máy và kết nối hiện có, chưa tính điện và Internet. |
| Render Free | 0,1 CPU, 512 MB RAM. Sleep sau 15 phút không truy cập, khoảng một phút đánh thức, cộng thời gian tải AI lần đầu. 750 giờ free/workspace/tháng. HTTPS quản lý sẵn, giới hạn HTTP phía Render đến 100 phút. Hobby công bố 5 GB outbound, 500 phút build chia sẻ, Starter build 2 CPU/8 GB RAM và 16 GB disk build. Giới hạn kích thước image và yêu cầu xác minh tài khoản cụ thể chưa xác nhận. | Peak RSS tiến trình Linux 572,3 MiB vượt mức RAM công bố. Tải suy luận tuần tự đã dùng gần 2 lõi trên container thử. Không có persistent disk Free. Postgres Free 1 GB hết hạn sau 30 ngày. 0 đồng chỉ trong quota và khi không phát sinh tính phí. Không phù hợp cho cấu hình bền vững đã yêu cầu. [Free](https://render.com/docs/free) · [Compute](https://render.com/docs/compute-plans) · [Build](https://render.com/docs/build-pipeline) · [Băng thông](https://render.com/hosting/static-sites) · [HTTP timeout](https://render.com/articles/why-does-my-render-app-time-out-after-30-seconds) |
| Hugging Face Docker Spaces | CPU Basic 2 vCPU, 16 GB RAM, 50 GB disk tạm, sleep mặc định khoảng 48 giờ. Docker Space chạy trên CPU Basic vẫn yêu cầu gói thuê bao. Chưa xác minh quota build, image, HTTP timeout và băng thông riêng. | Tài nguyên có triển vọng cho AI, thuê bao loại phương án theo ngân sách. [Phần cứng và điều kiện](https://huggingface.co/docs/hub/spaces-overview) · [Sleep](https://huggingface.co/docs/hub/spaces-gpus) |
| Neon Free | DB độc lập, không chạy WSGI/AI. Tài liệu công bố 1 GB/project, 100 CU-giờ/project/tháng, 5 GB egress/project/tháng, scale-to-zero sau 5 phút. Không thấy hạn 30 ngày trong mô tả Free thông thường. | Ứng viên DB tổng hợp nếu tìm được host compute phù hợp. Cần TLS và kiểm thử dialect; không giải quyết RAM/CPU hoặc model cache. [Gói dịch vụ](https://neon.com/docs/introduction/plans) · [Điều kiện thẻ](https://neon.com/faqs/best-backend-startup-mvp) |

Chưa đăng ký dịch vụ hay xác minh luồng billing bằng tài khoản. Nếu một dịch vụ bắt buộc thẻ hoặc thuê bao, loại khỏi thử nghiệm. Không giảm số mẫu hoặc thay mô hình để vừa quota. Chưa có phương án cloud 0 đồng được xác nhận đầy đủ.

Ngân sách độ trễ cần tính cả timeout frontend, cụ thể batch đăng ký tự động 22 giây và request ảnh kiosk 35 giây. Timeout dài ở proxy Render không loại được lỗi do cold start hoặc CPU throttling ở các route này.

## Docker Local đề xuất cho Task 7

1. Dùng `python:3.11-slim-bookworm` Linux amd64, chốt patch và digest sau khi kiểm tra wheel với Python 3.11. Cài CA certificates và chỉ thêm thư viện runtime theo smoke import/kiểm tra shared libraries, ví dụ `libgomp1` nếu cần. Thử wheel CPU từ index PyTorch hiện tại, chạy `pip check`. Không cài CUDA, OpenCV GUI hoặc toolchain vào image chạy. Đo disk build, image local và dung lượng registry nén riêng.
2. Dockerfile dùng lớp dependency riêng, sao chép có chọn lọc `facetrack/`, module detector/recognizer được adapter gọi, migrations và WSGI. `.dockerignore` loại Git, venv, .env, dữ liệu, instance, backup, cache, checkpoint và artifact cá nhân. Model được cấp riêng vào volume cache từ bản đã xác minh. Nếu cloud mất filesystem, cần nguồn phân phối checkpoint được phép, xác minh SHA-256 trước load và tính download vào cold start.
3. Một service Compose, project name riêng. Cổng container nghe `0.0.0.0:8080`, host bind `127.0.0.1:8081:8080` nếu trống. Với HTTPS, dùng hostname chính xác và cấu hình proxy đáng tin theo topology thực tế. Cloud sau này bind cổng provider yêu cầu và giữ cookie Secure, CSRF cùng origin. Không bật debug.
4. Entry point riêng dùng Waitress và factory, xác thực config, kiểm tra volume, chạy migration một lần có khóa triển khai trước khi serve hoặc dùng service one-shot. Chạy `python -m flask --app wsgi db upgrade` trên volume đã chỉ định. Bật WAL trên SQLite. Tạo chủ hệ thống bằng lệnh tương tác `python -m flask --app wsgi create-admin --owner` sau migrate, không tự sinh tài khoản mặc định. Health check nội bộ kiểm tra HTTP và DB đọc nhẹ, tách xác minh file model khỏi suy luận định kỳ. Kiểm tra cold start thực tế và giới hạn request hiện hữu.
5. Chạy UID không root, drop capabilities, no-new-privileges, root filesystem read-only nếu smoke test đạt, tmpfs cho thư mục tạm cần thiết. Chỉ volume DB ghi được, model cache mount read-only lúc serve. Giá trị thử ban đầu 2 CPU, 2 GiB RAM và một process. `START_DOCKER.bat` dùng Compose project riêng và kiểm tra cổng. `STOP_DOCKER.bat` chỉ `docker compose -p facetrack-local stop`. Không prune hay xóa volume.

## Dữ liệu bền vững và bảo mật

- Mount cả thư mục SQLite vào named volume riêng để DB, WAL và SHM cùng filesystem cục bộ. Giữ cache model riêng với tối thiểu 109 MiB payload và khoảng trống cho thay bản an toàn. Dự trù ban đầu 1 GiB cho volume DB local và đo tăng trưởng theo lớp, ngày công, audit, WAL và retention. Mỗi embedding float32 512 chiều chiếm 2.048 byte trước metadata và index. `Student.face_reference` và `FaceProfile.embedding_blob` nằm trong DB. Không cần volume ảnh cho web. Dùng volume riêng cho từng môi trường và DB thử.
- Backup SQLite bằng SQLite online backup API hoặc bản sao offline nhất quán. Không copy riêng tệp chính khi còn WAL. Mã hóa backup, giới hạn người đọc, giữ ngoài volume đang chạy, kiểm restore vào volume mới, chạy integrity/foreign-key check và kiểm quyền. Với Postgres dùng backup logic và test restore riêng. Chốt retention theo dữ liệu và quyền xóa hồ sơ.
- PostgreSQL chỉ cần khi host thiếu disk bền vững hoặc yêu cầu vận hành thay đổi. Cấu hình đã chuyển URL sang `postgresql+psycopg`, có nhánh insert/on-conflict và khóa hàng, một số migration có predicate PostgreSQL. Manifest chưa khai báo psycopg và launcher Waitress hiện chỉ nhận SQLite. Kiểm tra migration DB trắng, khóa phiên, ghi đồng thời, tính duy nhất, UTC và tenant isolation trước khi cân nhắc. Không di trú DB thật trong giai đoạn này.
- Embedding, DB và backup là dữ liệu sinh trắc/định danh cần kiểm soát truy cập. Chỉ dùng fixture tổng hợp khi thử cloud. Giữ checkpoint, DB, token, password và ảnh ngoài static, repo, build context và log. Giữ scope tổ chức, xác thực lại khi ghi, HTTPS/Secure cookie/CSRF và xác minh host. Duy trì một process trong thử nghiệm để draft và trạm hoạt động nhất quán.

## Kế hoạch Cloud Task 7–10

| Task | Phạm vi và tiêu chí |
| --- | --- |
| 7 | Chuẩn bị Docker Local theo kế hoạch, chạy migration và kiểm tra health, CPU-only AI, RAM cgroup, image, quyền non-root, loopback, start/stop riêng. Dùng volume thử. |
| 8 | Kiểm chứng lưu bền sau restart/recreate, backup/restore, hồi quy phiên và chấm công. Đo nhận diện, batch đăng ký, tải đồng thời và hành vi AI_BUSY trong Linux với dữ liệu tổng hợp. |
| 9 | Đánh giá lại host miễn phí theo số Linux, điều kiện tài khoản, HTTPS, quota và ghi bền. Nếu có ứng viên đạt ngân sách, thử dữ liệu tổng hợp và PostgreSQL nếu cần. |
| 10 | Nghiệm thu CPU/RAM, cold start, khôi phục, bảo mật, chi phí và rollback. Nếu cloud chưa đạt, ghi nhận Docker Local làm cấu hình triển khai và giữ Local/Ngrok hiện tại. |
