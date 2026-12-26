# Kiến trúc FaceTrack AI

```mermaid
flowchart LR
    B["Trình duyệt và webcam"] --> W["Waitress"]
    W --> F["Flask và Blueprint"]
    F --> S["Dịch vụ nghiệp vụ"]
    S --> A["Adapter AI trên CPU"]
    A --> M["MTCNN và InceptionResnetV1"]
    S --> D[("SQLite")]
    F -->|"HTML và JSON"| B
```

Waitress nhận HTTP từ trình duyệt hoặc proxy. Flask dựng trang Jinja và cung cấp endpoint cùng origin. Blueprint xử lý HTTP, xác thực và phân quyền. Service giữ quy tắc nghiệp vụ và giao dịch. SQLAlchemy truy vấn SQLite; Alembic nâng cấp lược đồ. Chart.js hiển thị dữ liệu do máy chủ tổng hợp và openpyxl tạo file Excel.

## Đăng nhập và quyền truy cập

Flask-WTF xác minh CSRF. Dịch vụ xác thực kiểm tra mật khẩu băm bằng Werkzeug và giới hạn lượt thử. Khi đăng nhập thành công, server thay phiên hiện hành của tài khoản trong DB. Request tiếp theo kiểm tra phiên trực tiếp; polling chỉ cập nhật giao diện. Đăng xuất, đổi mật khẩu hoặc khóa tài khoản có thể thu hồi phiên.

Admin dùng đơn vị được cấp. Super Admin chọn đơn vị thao tác. Truy vấn hồ sơ, mẫu nhận diện, ngày điểm danh và xuất báo cáo đều áp dụng phạm vi đơn vị. Các thao tác ghi kiểm tra lại phiên và quyền khi vào giao dịch, kể cả sau suy luận AI.

Ứng dụng giới hạn upload ở JPEG hoặc PNG tĩnh, tối đa 2 MiB và 2 triệu điểm ảnh mỗi ảnh. Request có giới hạn 7 MiB. Ảnh mang EXIF bị từ chối. Chính sách nội dung và quyền camera giới hạn theo origin. Bản triển khai công khai dùng host allowlist và lưu bí mật phiên bên ngoài mã nguồn.

## Quản lý sinh viên

Hồ sơ gắn với một đơn vị và chứa MSSV, họ tên, lớp, trạng thái hoạt động và mẫu đại diện nếu đã đăng ký. Khi đưa hồ sơ vào thùng rác, hệ thống loại hồ sơ khỏi tập nhận diện. Khôi phục kiểm tra xung đột MSSV. Xóa vĩnh viễn yêu cầu xác thực lại.

## Đăng ký khuôn mặt

1. Trình duyệt gửi thông tin sinh viên, xác nhận đồng ý và các nhóm ảnh từ webcam. Máy chủ giữ bản nháp trong bộ nhớ của tiến trình.
2. Pillow giải mã ảnh, adapter tuân thủ hợp đồng BGR và MTCNN phát hiện khuôn mặt. Pipeline lọc ảnh theo chất lượng và tính hợp lệ, sau đó InceptionResnetV1 thuộc họ FaceNet dùng trọng số VGGFace2 để tạo embedding 512 chiều.
3. Khi đủ 20 ảnh hợp lệ, máy chủ lấy trung bình các embedding, chuẩn hóa vector và ghi cùng hồ sơ trong một giao dịch. Vector đại diện được lưu trong DB. Luồng web không lưu ảnh camera làm tệp.

## Điểm danh và báo cáo

Trạm gửi từng khung. Server tìm mẫu trong tổ chức và lớp đang chọn. Cosine Similarity đo độ gần về hướng của hai vector và dùng ngưỡng kế thừa 0,60. Chế độ tự động yêu cầu mặc định ba khung liên tiếp xác nhận cùng danh tính và revision của mẫu. Khi ghi, server kiểm tra lại điều kiện của trạm và phiên. Giao dịch SQLite, khóa idempotency và ràng buộc duy nhất giữ đúng lượt hợp lệ đầu tiên. Thời gian lấy từ server, lưu UTC và quy về ngày Việt Nam.

Lịch sử, thống kê và Excel đọc dữ liệu theo đơn vị và bộ lọc. Quy tắc phân loại được tính trên server. Các thống kê về vắng mặt dựa trên ngày đã mở điểm danh.

## Cơ sở dữ liệu

| Bảng | Vai trò |
| --- | --- |
| `organizations`, `users`, `active_sessions` | Đơn vị, tài khoản và phiên hiện hành |
| `students` | Hồ sơ, mẫu đại diện và trạng thái xóa mềm |
| `classroom_settings`, `classroom_days`, `classroom_marks` | Cấu hình điểm danh, ngày đã mở và bản ghi từng sinh viên |
| `login_attempts`, `admin_audit_events` | Giới hạn đăng nhập và nhật ký quản trị |
| `employees`, `face_profiles`, `kiosk_devices`, `attendance_days`, `attendance_requests`, `work_schedules`, `calendar_exceptions` | Luồng chấm công nhân viên ở chế độ tương thích |

MSSV duy nhất trong nhóm hồ sơ chưa xóa mềm của mỗi đơn vị. Ràng buộc khóa ngoại kiểm tra liên hệ giữa sinh viên và bản ghi điểm danh. Xóa mềm giữ hồ sơ phục vụ khôi phục. Xóa vĩnh viễn gỡ định danh khỏi lịch sử theo quy tắc nghiệp vụ. SQLite bật khóa ngoại và dùng WAL tại các điểm vào Waitress. Tác vụ AI chạy ngoài giao dịch ghi để giữ thời gian khóa ngắn.
