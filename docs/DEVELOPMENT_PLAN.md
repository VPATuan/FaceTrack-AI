# Kế hoạch phát triển FaceTrack AI

Làm theo thứ tự dưới đây để có thể demo từng phần. Thiết kế chi tiết nằm trong [ARCHITECTURE.md](../ARCHITECTURE.md). Các giá trị nghiệp vụ đề xuất nằm trong [REQUIREMENTS.md](../REQUIREMENTS.md).

| Mốc | Công việc | Tiêu chí nghiệm thu |
| --- | --- | --- |
| M0 · Bảo toàn nền desktop | Sao lưu mã cục bộ, thiết lập ignore ở gốc, ghi môi trường desktop. Tạo môi trường web riêng, giải quyết dependency và chuẩn bị checkpoint AI. | Cây stage không chứa dữ liệu thật. Desktop import được bằng interpreter hiện tại. Môi trường web mới qua `pip check`, MTCNN và checkpoint nạp được ngoại tuyến trong môi trường thử. |
| M1 · Flask và database | App factory, cấu hình dev/test/demo, Blueprint, layout năm trang, model, migration, lệnh CLI tạo Admin. | Migration chạy trên SQLite sạch. Secret bắt buộc từ môi trường. Tạo Admin qua CLI và đăng nhập được khi M2 hoàn tất. |
| M2 · Xác thực và phân quyền | Flask-Login, hash, CSRF, vai trò, phiên DB, đổi mật khẩu, logout, polling. | Hai tài khoản hoạt động độc lập. Cùng tài khoản trên A và B chỉ còn một phiên hợp lệ. A nhận 401 ngay sau commit của B và chuyển trang vào lượt polling tiếp theo. Employee không truy cập được Admin API. |
| M4 · Tích hợp AI | Browser camera, adapter màu ảnh, kiểm tra chất lượng, đăng ký 3 ảnh, lưu/xóa mẫu, đối chiếu 1:1. | Trình duyệt trên thiết bị khác dùng camera qua HTTPS. Mẫu gắn đúng nhân viên và lưu riêng tư. Không mặt/nhiều mặt, mẫu thiếu, ảnh lỗi hoặc mặt không khớp đều bị từ chối. Kết quả đánh giá ngưỡng được ghi lại bằng dữ liệu được phép dùng. |
| Task 06 · Check-in/Check-out | Đã triển khai API và camera cho từng thao tác, biên nhận chống trùng, nghỉ trưa và trạng thái ngày công. | Kiểm tra biên giờ và qua ngày. Request đồng thời chỉ ghi một lần. Retry cùng khóa trong cùng phiên trả mốc cũ. Phiên hoặc mẫu bị thu hồi trong lúc suy luận không ghi được chấm công. |
| Task 07 · Dashboard, History và Analytics | Đã triển khai KPI Employee/Admin, biểu đồ Chart.js, bộ lọc, lịch tháng, phân trang và XLSX theo quyền. | Bộ test báo cáo đối chiếu số liệu tính tay, ngày nghỉ và tương lai, bộ lọc, phân quyền và nội dung thực tế của file xuất. |
| Task 08 · Administration | Hoàn thành tìm kiếm và quản lý tài khoản, đăng ký/thay/thu hồi mẫu, lịch ca và ngày nghỉ theo ngày hiệu lực, đường dẫn báo cáo từng nhân viên và nhật ký quản trị. | Test xác minh quyền Admin, CSRF, thu hồi phiên khi khóa/đổi username/đặt lại mật khẩu, mẫu mặt, cấu hình có hiệu lực tương lai, bảo toàn lịch sử và xuất Excel đúng quyền. |
| Task 09 · Giao diện và trải nghiệm | Hoàn thiện Login, Dashboard theo vai trò, Attendance, History và Administration bằng template, CSS và JavaScript. Dùng chung bộ icon, điều hướng responsive, toast, modal và trạng thái xử lý. Font có hỗ trợ tiếng Việt được phục vụ cục bộ. | Kiểm tra Edge ở 1440, 1100 và 390 px. Kiểm tra bàn phím, hiện/ẩn mật khẩu, cảnh báo mất phiên, Chart.js, camera mô phỏng, Check-in chỉ gửi một yêu cầu và modal xác nhận. |
| Task 10 · QA và rà soát bảo mật | 70 test tự động, Edge với polling, Waitress loopback tải 10 phiên trong 5 phút, đo AI trên ảnh tổng hợp và rà soát dependency. | Đã ghi [kết quả](TEST_REPORT.md) và [điểm còn chờ](SECURITY_REVIEW.md). Bản vá dependency và kiểm thử phần cứng/HTTPS thực tế là điều kiện trước demo công khai. |
| Task 11 · Local Server + Cloudflare Quick Tunnel | Chạy Waitress loopback, SQLite và AI trên máy Windows, mở URL HTTPS tạm qua `cloudflared` khi demo. Kiểm tra truy cập từ hai mạng, phân quyền, phiên, camera, giới hạn tài nguyên và sao lưu/phục hồi. | Qua [TEST_PLAN.md](TEST_PLAN.md) trên cấu hình demo. Trình duyệt truy cập cùng origin, camera hoạt động qua HTTPS, cổng origin chỉ lắng nghe loopback, thư mục riêng tư không phục vụ qua web. Dừng Tunnel sau demo. |
| Task 12 · Chấm công Kiosk | Thiết bị được Admin cấp mã, nhận diện 1:N, hồ sơ nhân viên có thể không có tài khoản Portal. Dùng chung bản ghi và quy tắc tính công. | Xác minh hồ sơ không tài khoản, consent, kích hoạt và thu hồi thiết bị, nhận diện nhiều nhân viên, từ chối kết quả mơ hồ, chống ghi trùng và thống kê. Thử thêm webcam thật trước khi demo. |

## Nội dung cần người dùng xác nhận

| Chủ đề | Mặc định đề xuất |
| --- | --- |
| Lịch và cách tính công | Mặc định thứ Hai đến thứ Sáu, 08:00–17:00, nghỉ trưa 12:00–13:00, dung sai 0. Trừ phần giao với nghỉ trưa. Admin tạo lịch từ ngày mai. Lịch đã lưu là phiên bản cố định để bảo toàn báo cáo. |
| Biên chấm công và chỉnh công | Check-in trước cuối ca, Check-out trước nửa đêm. Ngày thiếu Check-out không có thời lượng ước tính. Chỉnh công thủ công chưa thuộc MVP. |
| Vai trò và đăng ký mặt | Hai vai trò tách biệt. Admin trực tiếp đăng ký mặt cho Employee tại thiết bị chụp. Demo đăng ký lại thay vì tự nhập ảnh desktop. |
| Chính sách mẫu và liveness | Giữ một mẫu đại diện, không giữ ảnh gốc. Cần chốt thời hạn lưu, quyền thu hồi và điều kiện sử dụng dữ liệu người thật. Demo có giám sát khi chưa có liveness. |
| Phiên | Hạn tuyệt đối 8 giờ, polling 5 giây, phiên mới thay phiên cũ. |

Task 01–10 đã hoàn thành phần triển khai và kiểm thử local. Task 05.1 cập nhật kiến trúc demo local. [Hướng dẫn thử webcam và chấm công](WEBCAM_TEST.md). Thu hồi mẫu xóa embedding đang sử dụng trong SQLite. Ảnh desktop và bản sao lưu hiện hữu tuân theo chính sách lưu trữ riêng.

Task 11 đã chuẩn bị Waitress local, origin HTTPS loopback riêng, launcher Windows và `cloudflared` chính thức. Public Tunnel, HTTPS thực tế và kiểm thử hai máy/hai mạng còn chờ xử lý điểm bảo mật Task 10 và xác nhận mở công khai. [Hướng dẫn triển khai](DEPLOYMENT_GUIDE.md) · [Rà soát bảo mật](SECURITY_REVIEW.md)
## Task 13 · Điểm danh sinh viên

Luồng mặc định dùng tài khoản quản lý, hồ sơ sinh viên độc lập, camera thu mẫu có đồng ý và máy điểm danh giới hạn quyền. Tiêu chí nghiệm thu gồm điểm danh 1:N từ cùng một trình duyệt, từ chối người lạ, chống ghi trùng, báo cáo/XLSX đúng thời gian và xác thực lại để thoát chế độ dùng chung.
## Task 14 · Super Admin và Multi-Tenant

Nghiệm thu quản lý tài khoản, thu hồi phiên từng Admin, dữ liệu theo đơn vị trong cả cập nhật hồ sơ, điểm danh và xuất Excel, cùng migration bảo toàn đơn vị mặc định.
