# Task 10 · Báo cáo kiểm thử

**Kết quả bộ tự động** — 70 test đã chạy, **70 PASS, 0 FAIL, 0 SKIP**, trong 47,735 giây. Các bước kiểm tra riêng bên dưới không được cộng vào số test `unittest`. Kiểm thử trên một máy Windows, Python 3.11, Intel Core i7-13650HX, 20 luồng logic, RAM khoảng 15,7 GiB.

| Nhóm | Bằng chứng chạy thực tế |
| --- | --- |
| Chức năng | Hồi quy xác thực, Admin/Employee, nhiều phiên đồng thời, thay phiên và Logout phiên cũ, camera/mẫu mặt, Check-in/Check-out, duplicate, trạng thái ngày công, History và XLSX. Test bổ sung cho lỗi ghi biên nhận đã chứng minh transaction rollback cả bản ghi công. |
| Trình duyệt | Edge headless với SQLite thử nghiệm và camera mô phỏng. Hai browser context đăng nhập cùng tài khoản. Cookie cũ trả 401 ngay và polling đưa tab cũ về Login với thông báo thay phiên. Xác minh cả đổi mật khẩu, Logout, Check-in chỉ gửi một POST, modal, biểu đồ và tải XLSX. Trình duyệt tải asset cùng origin. |
| Dependency và schema | `pip check` thành công. `flask db check` trên SQLite local không phát hiện drift. Migration chạy lại trên DB rỗng trong kiểm thử. Dependency audit có advisory còn mở, xem [rà soát bảo mật](SECURITY_REVIEW.md). |
| Security regression | Kiểm tra CSRF, cookie trước login không thừa hưởng phiên, escape HTML, ký tự truy vấn được xử lý theo nghĩa đen, IDOR, giới hạn thử, ảnh quá lớn/lỗi, từ chối EXIF và secret Tunnel ngắn. URL trực tiếp tới DB, ảnh và checkpoint bị từ chối. |
| Waitress | HTTP loopback với header Cloudflare mô phỏng. Host sai và scheme HTTP nhận 400. Header forwarded ngoài cấu hình bị bỏ qua. Cookie qua scheme HTTPS có Secure, HttpOnly và SameSite. Không xuất CORS cho origin lạ. SQLite chạy WAL. |
| Phục hồi | Đã sao lưu và mở lại SQLite thử nghiệm. `quick_check` đạt, tài khoản còn nguyên, cookie của snapshot nhận 401 sau khi đổi secret. Checkpoint thiếu trả `AI_UNAVAILABLE` 503. |
| Desktop | SHA-256 của 7 tệp mã trùng bản sao lưu. `import main` và mở cửa sổ Qt ở chế độ offscreen thành công với checkpoint local. Không chạy webcam desktop vật lý. |

## Số đo trên máy kiểm thử

Bài tải Waitress kéo dài **300 giây**, gồm **10 phiên giả lập** và từng đợt **2 request xác minh đồng thời**. Tất cả **720 request đọc** trả 200, p95 gộp **39,04 ms**. Trong 40 request AI, **20 trả 422 NO_FACE** với ảnh đen tổng hợp và **20 trả 503 AI_BUSY** khi khóa suy luận đang bận. p95 của các request hoàn tất phát hiện là **106,77 ms**. Lượt nạp lần đầu ở lần chạy hoàn tất là **5.390,94 ms**. Lần thử trước với timeout client 10 giây đã hết thời gian chờ tại bước nạp model, trước khi bắt đầu đo tải.

Waitress dùng trung bình **1,21% của một luồng CPU logic** trên cả 300 giây, gồm thời gian nghỉ giữa các cụm request. Đỉnh working set là **555,03 MiB**. Thước đo này không đại diện cho một luồng AI chạy liên tục.

Mô hình thật chạy trên ảnh tổng hợp, 30 vòng mỗi bước. MTCNN trên ảnh trống 640×480 có p95 **26,01 ms**. Tạo embedding 512 chiều trên ảnh cắt nhiễu 160×160 có p95 **103,09 ms**. CPU trung bình theo một luồng logic lần lượt **172,87%** và **193,79%** trong các vòng đo. Đỉnh working set tiến trình đối sánh là **538,21 MiB**. Đây là thời gian từng bước trên dữ liệu tổng hợp, không phải độ trễ hoặc độ chính xác nhận diện khuôn mặt thật.

## Đã sửa và còn chờ

- Thêm CSP, quyền camera cùng origin, Referrer-Policy tương thích CSRF HTTPS và `nosniff` cho phản hồi static. Tunnel đòi secret tối thiểu 32 byte. JPEG/PNG chứa EXIF bị chặn trước bộ giải mã Pillow.
- Nâng cấp Pillow và PyTorch/torchvision chưa thực hiện do automatic approval review từ chối. Duy trì checkpoint local đã đối chiếu SHA-256. Cần hoàn tất cập nhật dependency web và chạy lại regression trước khi mở URL công khai.

## Thử trực tiếp trước khi mở demo

Các bước dưới đây chưa chạy và nằm ngoài số test tự động.

1. Trên máy Windows, thử webcam vật lý trong web và desktop. Trong web, thử cấp/từ chối quyền, rút camera, chuyển trang và kiểm tra camera dừng.
2. Với người có đồng ý, Admin thu 3 mẫu từ webcam, Employee thực hiện Check-in rồi Check-out. Đối chiếu mốc trong History và XLSX. Thử người không khớp và điều kiện ánh sáng khác. Chưa có Liveness Detection, nên ảnh hoặc video phát lại vẫn có thể đánh lừa hệ thống.
3. Ở Task 11, dùng hai máy ở hai mạng với URL HTTPS được cấp. Kiểm tra cookie, CSRF, polling thay phiên, camera, CORS, tải XLSX và các đường dẫn dữ liệu riêng tư. Task 10 chưa cài hoặc mở Cloudflare Tunnel và chưa kiểm thử Internet hay nhiều máy vật lý.

## Task 11 · Chuẩn bị triển khai trên Windows

| Kiểm tra | Kết quả |
| --- | --- |
| Hồi quy `.venv-web` | `unittest discover` chạy 70 test trong 44,614 giây. PASS 70, FAIL 0, SKIP 0. |
| Phụ thuộc và migration | `pip check` báo không có xung đột. `flask db check` không thấy thay đổi cần migration. Không chạy nâng cấp schema trên DB hiện tại. |
| Waitress và SQLite | Hai lượt khởi động origin HTTP 8081 trên loopback, trang Login và static trả 200. `PRAGMA quick_check` trả `ok` và số bản ghi từng bảng giữ nguyên trước và sau các lượt chạy. |
| Origin Tunnel mô phỏng | Waitress 8080 qua loopback từ chối HTTP thiếu thông tin proxy và hostname ngoài cấu hình. Request mô phỏng proxy HTTPS nhận cookie Secure, HttpOnly, SameSite=Lax. Đường dẫn tệp SQLite và vị trí static thử nghiệm trả 404. |
| Launcher và cloudflared | Hai script qua kiểm tra cú pháp PowerShell. Bản Windows x64 `2026.12.0` chạy được lệnh `--version` sau khi đối chiếu SHA-256 từ bản phát hành chính thức. |
| HTTPS công khai | Chưa mở Quick Tunnel. Chưa có URL thật, chưa kiểm tra truy cập hai máy/hai mạng, camera vật lý hoặc các bước A–G qua Internet. |

Test origin mô phỏng dùng hostname thử cục bộ. Kết quả không thay thế kiểm tra qua Cloudflare thật. Rủi ro dependency từ Task 10 vẫn chờ xử lý. [Rà soát bảo mật](SECURITY_REVIEW.md) · [Các bước kiểm thử thủ công](DEPLOYMENT_GUIDE.md)

## Task 12 · Attendance Kiosk

- Bộ hồi quy chạy 74 test, 74 PASS, 0 FAIL, 0 SKIP. Các ca Kiosk bao gồm tạo hồ sơ không tài khoản, xác nhận đồng ý, nhận diện hai nhân viên bằng mẫu tổng hợp, từ chối người lạ/nhiều khuôn mặt/kết quả mơ hồ, thu hồi quyền, gửi lại biên nhận, hai request đồng thời và đối chiếu thống kê.
- Migration `71e76d2bc508` chạy trên bản sao SQLite trước khi chạy trên database hiện tại. Kiểm tra schema, `quick_check`, khóa ngoại và số bản ghi hiện tại đều đạt. Smoke test dùng database hiện tại trả `200` cho trang Kiosk và `401` cho thiết bị chưa được cấp quyền.
- Edge headless trên Waitress loopback với video tổng hợp và mô hình giả lập đã đi qua kích hoạt, gửi frame Check-in, hiển thị mã nhân viên và quay lại màn hình kích hoạt sau khi Admin thu hồi quyền.
- Chưa xác minh webcam vật lý, độ chính xác đối sánh 1:N trên người thật hoặc luồng Kiosk qua Cloudflare Quick Tunnel. Chưa có Liveness Detection.
## Task 13 · Điểm danh sinh viên

- Chạy 77 kiểm thử tự động. PASS 77, FAIL 0, SKIP 0. Bao phủ luồng quản lý mặc định, Single Session, khóa quyền khi trình duyệt đang dùng chung, mở khóa bằng mật khẩu, consent, nhận diện 1:N với mẫu tổng hợp, bản ghi duy nhất, đi muộn, vắng mặt sau khi đóng, lịch sử, Excel và Trusted Hosts trong HTTPS mô phỏng.
- Edge headless trên Waitress loopback đã chụp ba khung hình tổng hợp, lưu mẫu, Check-in tại máy điểm danh, chặn truy cập quản trị và xác thực lại để thoát. Checkpoint AI thật đã tải local và từ chối khung JPEG trống với mã `NO_FACE`.
- Migration `84b2d010af02` đã qua bản sao thử và đã áp dụng trên SQLite hiện tại. Schema, số bản ghi cũ, kiểm tra toàn vẹn và khóa ngoại đều đạt.
- Chưa đo độ chính xác với sinh viên thật, chưa thử webcam vật lý hoặc Cloudflare HTTPS công khai. Chưa có Liveness Detection.
## Task 14 · Super Admin và Multi-Tenant

- Bộ hồi quy chạy 79 test. PASS 79, FAIL 0, SKIP 0. Kiểm tra cấp hai Admin, tìm kiếm, chỉnh sửa, đặt lại mật khẩu, khóa/mở khóa, thu hồi phiên và Single Session độc lập.
- Hai đơn vị có cùng MSSV và ngày điểm danh trong fixture. Kiểm tra ID chéo khi đọc và sửa hồ sơ, thu hồi mẫu, gallery 1:N, lịch sử, Excel và cấu hình giờ. Admin thường bị từ chối khi gọi quản lý tài khoản hoặc truy cập route cũ không phân tenant.
- Kiểm tra HTTP bằng Waitress loopback ở chế độ Local và Tunnel với header HTTPS mô phỏng. Super Admin đăng nhập, nhận cookie đúng cấu hình và mở trang quản lý tài khoản. Chưa thử Tunnel công khai, webcam thật hoặc nhiều máy vật lý.
- Migration `f54af8010bc1` chạy trên bản sao có dữ liệu trước khi chạy trên SQLite chính. Sau nâng cấp, hash mật khẩu hiện hữu, embedding và bản ghi điểm danh cũ trùng trước migration. SQLite qua kiểm tra schema, toàn vẹn, khóa ngoại. `local-admin` là Super Admin trong đơn vị mặc định.
## Task 14.2 · Xóa và khôi phục sinh viên

- 85 test tự động, 85 PASS, 0 FAIL, 0 SKIP. Bốn ca mới kiểm tra xóa/khôi phục, MSSV xung đột, chặn điểm danh và nhận diện đang chạy, lịch sử/Excel, Dashboard, xác thực lại, truy cập chéo đơn vị và bảo toàn sinh viên khác.
- Edge headless ở viewport 390 px kiểm tra hộp thoại có họ tên/MSSV, thông báo thành công, tên người xóa trong Thùng rác và thao tác khôi phục. Waitress loopback chạy xóa mềm/khôi phục ở Local Mode, ngrok và Cloudflare với forwarded headers HTTPS mô phỏng. Chưa kiểm tra hai URL công khai.
- Migration `b2406e21c39a` đã chạy sau khi sao lưu và đối chiếu bản sao. Dữ liệu cũ, embedding và lịch sử trên SQLite chính đối chiếu trùng trước migration. Các thao tác xóa trong bài test dùng SQLite thử nghiệm.


## Task 5 · Kiểm thử tích hợp cuối

Baseline 102 PASS. Suite cuối **103 PASS, 0 FAIL, 0 SKIP**. Xem [báo cáo cuối](AUTOMATION_FINAL_REPORT.md) để đối chiếu benchmark, kiểm thử còn lại và điều kiện phát hành.
