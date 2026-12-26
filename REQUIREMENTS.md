# Yêu cầu hệ thống

## Phạm vi

FaceTrack AI phục vụ điểm danh sinh viên trong các đơn vị được cấu hình. Người quản lý vận hành trạm camera. Sinh viên được nhận diện tại trạm và không cần tài khoản web riêng. Bản desktop có điểm vào riêng. Luồng chấm công nhân viên cũ được giữ ở chế độ tương thích bật riêng.

## Chức năng

- Đăng nhập, đăng xuất, đổi mật khẩu và giới hạn mỗi tài khoản ở một phiên hiện hành.
- Quản lý đơn vị và tài khoản quản lý. Mỗi yêu cầu nghiệp vụ phải được kiểm tra theo đơn vị đang thao tác.
- Quản lý hồ sơ sinh viên theo MSSV, họ tên và lớp. Hỗ trợ chỉnh sửa, đưa vào thùng rác, khôi phục và xóa vĩnh viễn theo quyền.
- Đăng ký mẫu tự động với sự đồng ý của sinh viên. Hồ sơ mới và mẫu chỉ được lưu khi đủ 20 ảnh hợp lệ.
- Mở trạm theo lớp, nhận diện qua nhiều khung hình và ghi điểm danh tự động. Có quét thủ công khi tắt chế độ tự động.
- Ghi theo đồng hồ máy chủ. Lượt lặp giữ nguyên giờ và trạng thái của lần hợp lệ đầu tiên. Xem lịch sử, thống kê và xuất Excel.

## Phân quyền

| Vai trò | Phạm vi |
| --- | --- |
| Super Admin | Quản lý đơn vị và tài khoản Admin, chọn đơn vị làm việc và thực hiện nghiệp vụ trong phạm vi đang chọn |
| Admin quản lý đơn vị | Quản lý sinh viên, mẫu khuôn mặt, cài đặt điểm danh, trạm và báo cáo trong đơn vị được cấp |
| Sinh viên | Tham gia đăng ký và điểm danh tại trạm do quản lý vận hành |

## Yêu cầu phi chức năng

- Phiên được kiểm tra phía máy chủ. Dùng hash mật khẩu, CSRF cho thao tác ghi và HTTPS với cookie Secure khi truy cập từ xa.
- Giới hạn kích thước ảnh và request. Xử lý ảnh điểm danh trong bộ nhớ; bảo vệ embedding, DB, checkpoint và bản sao lưu.
- Lưu mốc thời gian UTC, xác định ngày nghiệp vụ theo `Asia/Ho_Chi_Minh`. Giữ tính nhất quán khi nhiều request đến cùng lúc.
- Dùng migration để chuẩn bị và nâng cấp DB. Kiểm tra backup trước khi phục hồi. Xem [kiến trúc](ARCHITECTURE.md).

## Phần mềm và phần cứng

Cần trình duyệt hỗ trợ webcam, camera và máy chủ chạy Python 3.11 với hai manifest web, hoặc Docker Desktop chạy Linux containers. Luồng AI dùng CPU và checkpoint VGGFace2 đã xác minh. Cần kết nối Internet cho Ngrok, Railway và tải dependency hoặc checkpoint lần đầu. Dung lượng RAM và CPU phù hợp phụ thuộc số trạm và tải. Các số đo tham khảo nằm trong [báo cáo kiểm thử](docs/TEST_REPORT.md).

## Giới hạn và hướng phát triển

Các chức năng trên thuộc phạm vi hiện tại. Chống phát lại ảnh hoặc video, đánh giá độ chính xác trên tập đại diện và kiểm thử tải nhiều trạm là các hướng phát triển. SQLite tạm trên Railway phù hợp cho demo trong thời hạn dịch vụ.
