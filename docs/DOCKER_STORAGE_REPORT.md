# Cloud Task 8 · Lưu trữ bền vững và toàn vẹn dữ liệu

**Giữ SQLite và hai named volume Docker hiện tại.** Kiểm thử dùng dữ liệu tổng hợp trên Compose project riêng. Container FaceTrack đang vận hành chỉ được kiểm tra metadata, mount và quyền tệp. Hai container PythonMMT được đối chiếu trước và sau bằng container ID.

## Kiến trúc lưu trữ

| Nơi lưu | Thành phần |
| --- | --- |
| Image `facetrack-ai:local` | Python, thư viện web và AI, mã nguồn, migration, static assets và trọng số MTCNN đi kèm facenet-pytorch. DB và checkpoint VGGFace2 được cấp ở runtime qua volume. |
| `facetrack-ai_database` → `/app/instance` | `facetrack.sqlite3` và các tệp WAL/SHM cùng thư mục. DB chứa người dùng và password hash, tổ chức, phiên hiện hành, sinh viên, lịch sử điểm danh và audit. Dữ liệu thống kê được tính từ các bản ghi DB. `students.face_reference` lưu embedding sinh viên, `face_profiles.embedding_blob` lưu embedding nhân viên, cùng metadata hồ sơ tương ứng. File `docker-secret` giữ khóa ký cookie phiên và `docker.lock` giữ khóa tiến trình. |
| `facetrack-ai_models` → `/models` | `20180402-114759-vggface2.pt`, được kiểm SHA-256 khi nhập cache và khi load. Đọc lại model vào RAM mỗi lần process mới khởi động. Checkpoint đã có được tái sử dụng trên đĩa. |
| Host Windows | `compose.yaml`, launcher và mã nguồn, checkpoint chuẩn bị trong `instance/torch/checkpoints/` để nhập vào volume model. Bind mount nguồn checkpoint chỉ đọc và chỉ dùng khi nhập. DB native Windows không nằm trong mount của Compose. Bản backup xuất ra host theo hướng dẫn và được bảo vệ riêng. |
| Biến môi trường | `FACETRACK_DOCKER_PORT` chọn cổng loopback ở host. `FACETRACK_ENV=local`, các cờ Torch và cấu hình khởi tạo trong image/Compose điều khiển runtime. Docker factory đọc DB/checkpoint theo đường dẫn cố định và khóa phiên từ file volume. Launcher vô hiệu việc nạp `.env` tự động của Compose. |
| Container tạm và RAM | Root filesystem chỉ đọc, `/tmp` là tmpfs 32 MiB. Bản backup trung gian chỉ ở tmpfs trước khi chép ra host. Ảnh camera xử lý trong bộ nhớ. Bản nháp đăng ký và tiến độ xác nhận nhiều khung mất khi tiến trình restart. |

Runtime chạy UID/GID `10001:10001`. Hai thư mục volume có mode `0700`. File DB mode `0644` nằm trong thư mục giới hạn theo owner. File checkpoint và `docker-secret` mode `0600`. Cả hai volume hiện mount ghi được cho UID ứng dụng, gồm việc nhập checkpoint bằng một lệnh one-shot. Named volume thuộc Docker Desktop. Giữ quyền truy cập Docker Engine giới hạn theo người vận hành.

## Persistence và integrity

Kiểm thử riêng xác nhận sau mỗi mốc có Super Admin, bản ghi sinh viên, embedding sinh viên, hồ sơ và embedding nhân viên, dữ liệu hai tổ chức, lịch sử và kết quả thống kê. Đối chiếu nội dung embedding byte-for-byte, revision hồ sơ, khóa phiên và cache dựa trên metadata tệp trước/sau, và SHA-256 checkpoint. Trạng thái ứng dụng và AI được xác nhận qua HTTP 200.

| Kịch bản | Kết quả |
| --- | --- |
| Migration từ `f54af8010bc1` tới `b2406e21c39a` | PASS. Hồ sơ sinh viên tổng hợp được tạo ở revision trước vẫn còn khi volume boot bằng phiên bản hiện tại. |
| Container và process restart | PASS. Process Waitress khởi động lại trong cùng container; dữ liệu, khóa phiên và checkpoint tồn tại. |
| Stop/start | PASS. Cùng container ID và cùng volume. |
| Remove và recreate | PASS. Container ID mới, dữ liệu và cache giữ nguyên. |
| Compose down/up | PASS. Xóa container và network thử, giữ các named volume. |
| Image rebuild và force-recreate | PASS. Dùng tag image thử riêng, lớp build cache được tái sử dụng. |
| Backup online và restore sang project mới | PASS. DB đích được kiểm tra trống và phục hồi từ SQLite snapshot chỉ đọc. Sau khi khởi động, ứng dụng đọc lại hồ sơ, embedding, lịch sử, thống kê và dữ liệu tenant. App tạo khóa phiên riêng và dùng checkpoint đã xác minh được nhập lại. |

SQLite trả `integrity_check = ok`, `foreign_key_check` trả **0 vi phạm**, `foreign_keys = 1` và `journal_mode = wal`. Kiểm thử ghi trùng mã sinh viên trong cùng đơn vị và ghi trùng điểm danh đều bị UNIQUE từ chối. Mã sinh viên giống nhau ở hai đơn vị được chấp nhận, còn liên kết điểm danh sang sinh viên của đơn vị khác bị khóa ngoại từ chối.

Hai writer dùng kết nối riêng và `BEGIN IMMEDIATE`. Mốc hợp lệ đầu tiên **07:55** được lưu, lần ghi **08:15** không ghi đè. Báo cáo vẫn phân loại có mặt và thống kê 100% cho tenant có lượt hợp lệ, 0% cho tenant đối chứng. Thử khóa độc lập xác nhận writer thứ hai nhận `SQLITE_BUSY` trong khi reader WAL vẫn đọc được, rồi writer lấy được khóa sau rollback. Regression kiểm thêm ghi điểm danh đồng thời qua hai trạm, rollback toàn bộ hồ sơ khi request đăng ký gặp lỗi DB, kiểm tra phiên trong luồng nghiệp vụ và phạm vi tenant.

## Backup và vận hành

- Tạo snapshot nhất quán bằng SQLite Backup API và xác minh integrity trước khi lưu. Một snapshot chứa đồng thời dữ liệu nghiệp vụ, embedding, cấu hình đơn vị và password hash. Không chép riêng tệp DB đang hoạt động trong chế độ WAL. Lệnh `docker compose cp` trong hướng dẫn trước trả lỗi khi nguồn nằm trên tmpfs. Đã thay bước xuất bằng đọc từ trong container và ghi file nhị phân ở host.
- Giữ bản backup được mã hóa và có quyền truy cập riêng. Giữ nguồn checkpoint đúng digest để nạp vào volume mới. Khóa phiên nằm ngoài SQLite. Khôi phục với khóa mới yêu cầu đăng nhập lại; chỉ lưu riêng khóa cũ qua kênh bảo mật nếu cần giữ phiên.
- Khôi phục vào Compose project mới trên cổng loopback khác. Snapshot đầy đủ dùng `mode=ro&immutable=1` trên bind mount chỉ đọc. Lần thử chỉ dùng `mode=ro` không đọc được snapshot giữ WAL mode trên filesystem chỉ đọc. Bản thử cuối kiểm tra đích trống, toàn vẹn, khóa ngoại và startup. Tệp backup trung gian tổng hợp trên host đã được dọn sau kiểm thử; volume thử được giữ để đối chiếu. [Lệnh backup và restore](DOCKER_DEPLOYMENT_GUIDE.md)
- Launcher trên bản sao cô lập từ chối cổng 8082 đang bận. START hai lần dùng cùng container ID. STOP dừng đúng project thử. Kiểm thử thay tên Compose project và thay thao tác mở trình duyệt bằng in URL để tránh tác động bản đang vận hành.

## Yêu cầu lưu trữ khi triển khai Cloud

DB nghiệp vụ và embedding là dữ liệu bắt buộc phải bền vững. Giữ khóa phiên ổn định bằng cơ chế secrets của host. Với SQLite, cần filesystem bền vững tương thích WAL, file locking và một instance ghi. Mount cả thư mục chứa DB và sidecar. Nếu host chỉ có filesystem tạm hoặc cần nhiều instance ghi, nên đánh giá PostgreSQL và kiểm thử driver, migration, khóa và giao dịch riêng.

Checkpoint có thể được tái tạo từ bản chuẩn đã xác minh. Cache bền vững giúp giảm thời gian cold start và lượt tải. Object storage có thể phục vụ backup mã hóa hoặc phân phối checkpoint, nhưng luồng web hiện không cần nơi lưu ảnh, và DB SQLite cần filesystem hỗ trợ khóa thay vì mount object trực tiếp. Giới hạn người truy cập backup, thiết lập retention và kiểm restore định kỳ. Task 8 dùng dữ liệu tổng hợp và không triển khai cloud.

## Kết quả kiểm thử và giới hạn

Suite Linux trên `facetrack-ai:local`, network cô lập và SQLite tạm đạt **103 PASS, 0 FAIL, 0 SKIP** trong 72,415 giây. Suite bao gồm authentication, quản lý sinh viên, đăng ký tự động, điểm danh, isolation và tính nhất quán. Kiểm thử trên volume dùng I/O, SQLite, checkpoint và startup thật; các đường nhận diện thành công trong regression dùng AI giả lập. Hai lỗi ban đầu thuộc harness kiểm thử: đọc ORM instance đã detach và đếm SQL `Select` trước khi thực thi. Đã sửa phép kiểm tra, chạy lại và xác nhận các điều kiện. Một bước launcher cũng cần gọi Windows PowerShell bằng đường dẫn đầy đủ trong môi trường kiểm thử.

Chưa kiểm thử webcam vật lý, dữ liệu sinh trắc thật, recovery sau mất điện hoặc failover cloud. Số RAM 421,8 MiB và CPU 0,01% do người dùng đo là snapshot tại một thời điểm. Chi phí dịch vụ phát sinh **0 đồng**.
