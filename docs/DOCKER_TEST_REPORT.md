# Cloud Task 7 · Báo cáo kiểm thử Docker Local

Nhánh `feature/cloud-deployment`, baseline `ffe54b0`. Phiên kiểm thử dùng Docker Engine 29.10.2, context `desktop-linux`. Image `facetrack-ai:local` build thành công, Linux amd64, Python 3.11.18, UID/GID 10001, `pip check` đạt. Image có kích thước **1.690.398.831 byte** theo Docker (1,69 GB hoặc 1,57 GiB). Checkpoint VGGFace2 tách khỏi image và lưu trong volume. Container chạy CPU-only với 2 vCPU, 2 GiB RAM, Torch 2.6.0+cpu, CUDA unavailable, hai Torch threads.

## Kiểm thử chức năng

| Bài kiểm thử | Kết quả |
| --- | --- |
| Compose và HTTP qua cổng host | Bind `127.0.0.1:8082`, cổng container 8080. Trang đăng nhập, CSS, health và AI readiness trả HTTP 200 khi có checkpoint hợp lệ. |
| Ứng dụng không có model | `/healthz` đạt, `/readyz/ai` trả 503. Import checkpoint đúng SHA-256 rồi recreate, AI readiness trả 200. |
| SQLite và Super Admin | DB trắng tự migrate đến `b2406e21c39a`, WAL bật, integrity check OK. Tạo Super Admin bằng command CLI qua test runner, mật khẩu ngẫu nhiên trong bộ nhớ, không in ra. Tài khoản thử chỉ nằm trong project thử nghiệm. |
| HTTP/Waitress | Tiếng Việt UTF-8, CSS 200, login hợp lệ, CSRF chặn POST thiếu token với HTTP 400, phiên cũ trả 401 sau login mới. Header `Permissions-Policy` cho camera cùng origin. |
| Trình duyệt | Edge headless xác nhận `isSecureContext` và `getUserMedia` mở một video track camera giả lập qua trang loopback. Webcam vật lý và prompt cấp quyền tương tác cần kiểm thủ công. |
| Lưu trữ | Super Admin thử, blob embedding tổng hợp 2.048 byte và checkpoint đúng digest được đọc lại qua restart cùng container ID, rồi qua force-recreate với ID mới. Volume SQLite Windows không được gắn. |
| Backup | SQLite online backup trong project thử đạt integrity check và giữ blob embedding tổng hợp. |
| Launcher | `START_DOCKER.bat` build, nhập checkpoint và báo cần tạo Super Admin. `STOP_DOCKER.bat` dừng đúng service. Khởi động lại giữ container ID, volume và AI readiness. `facetrack-ai-web-1` đang healthy, DB riêng chưa có Super Admin. Cả hai container PythonMMT vẫn healthy. |
| Luồng nghiệp vụ | Fixture tích hợp đi qua đăng ký đủ 20 ảnh, chấm công tự động bằng ba khung xác nhận và quét lại thủ công giữ mốc đầu. Suite bao phủ dữ liệu đa đơn vị, phiên, chống trùng, bảo toàn đúng giờ, phục hồi sinh viên, Local và chính sách Ngrok. |

Windows native `.venv-web`, Python 3.11.9, `pip check` đạt. Lần đầu sandbox từ chối socket loopback, gây 4 lỗi kiểm thử Waitress. Chạy lại với quyền phù hợp đạt **103 PASS, 0 FAIL, 0 SKIP**, 75,019 giây. Linux trong image, network cô lập và SQLite tạm đạt **103 PASS, 0 FAIL, 0 SKIP**, 207,008 giây. Kiểm thử Ngrok sử dụng origin Waitress loopback và header mô phỏng. Chưa mở đường hầm public hoặc chạy test webcam thật.

## Benchmark trên image đã build

| Mốc chạy Compose | Kết quả |
| --- | ---: |
| Lần đầu tới healthy, gồm tạo volume, migrate SQLite và chờ probe, chưa có AI | 6,916 s |
| Force-recreate tới healthy sau import checkpoint, gồm stop/start và probe | 7,457 s |
| Tải và xác minh model trong startup | 3,365 s |
| Application idle chưa tải AI, cgroup current / peak | 85,21 / 96,00 MiB |
| Application đã tải AI, cgroup current / peak | 428,72 / 468,86 MiB |

Thử thực hiện trong container đo riêng từ cùng image, với 2 vCPU và 2 GiB, checkpoint mount chỉ đọc. Không cài gói trong lúc đo. Ảnh nhiễu BGR tổng hợp 640×480 và crop 160×160. CPU đo bằng tỷ lệ CPU time/wall time, đơn vị lõi logic tương đương. RSS peak tiến trình có thể khác cgroup do cách hạch toán trang chia sẻ. Peak runtime cgroup quan sát được là 468,86 MiB trong service và 461,50 MiB trong benchmark chuyên biệt, chưa gồm tải đồng thời từ nhiều trạm.

| Phép đo | Số lần | Trung vị / lớn nhất (ms) | CPU |
| --- | ---: | ---: | ---: |
| Tải model trong container benchmark | 1 | 3.059,0 | 1,04 |
| MTCNN landmarks trên ảnh không có mặt | 25 | 20,73 / 70,29 | 1,99 |
| Embedding đơn, crop tổng hợp | 25 | 52,18 / 66,01 | 1,99 |
| Embedding batch 4 | 5 | 132,40 / 169,46 | 2,00 |
| Đối sánh 100 vector tổng hợp, tách decode và suy luận | 100 | 1,18 / 2,06 | 1,16 |
| Nhận diện nhánh NO_FACE, gồm decode và MTCNN | 25 | 24,91 / 33,84 | 1,98 |
| 20 ảnh tổng hợp qua 5 batch, tất cả NO_FACE | 5 | 572,76 / 604,59 | 2,00 |

RSS peak của tiến trình benchmark là **575,09 MiB**. Fixture Flask test-client dùng AI giả lập ghi đủ 20 mẫu trong năm POST tổng cộng **35,12 ms**, gồm lần lưu SQLite. Ba POST tự động tổng cộng **25,48 ms**, lần cuối HTTP 201; POST thủ công lặp giữ mốc cũ trong **9,07 ms**. Số đo fixture không gồm camera hay truyền mạng. Ảnh tổng hợp không tạo được bộ 20 ảnh qua bộ kiểm tra chất lượng thật, nên chưa có độ trễ của lần đăng ký hoặc điểm danh thành công với toàn bộ AI hoạt động trên ảnh hợp lệ.

## Giới hạn vận hành

- Benchmark chưa kiểm thử nhiều trạm đồng thời. Các mốc đã xác nhận dùng một process chung cho AI và draft trong bộ nhớ.
- Rerun thử nghiệm Windows cần quyền loopback phù hợp trong phiên Codex. Docker Engine cũng cần quyền named pipe, dùng cơ chế cấp quyền của môi trường để thực thi.
- Phí dịch vụ bổ sung **0 đồng**. Chưa có triển khai cloud.

[Hướng dẫn sử dụng](DOCKER_DEPLOYMENT_GUIDE.md)
