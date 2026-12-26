# Tổng kết FaceTrack AI

FaceTrack AI hỗ trợ quản lý sinh viên và điểm danh bằng webcam theo tổ chức. Super Admin quản lý đơn vị và tài khoản. Tài khoản quản lý trong đơn vị đăng ký sinh viên, vận hành trạm và xem báo cáo theo quyền. Desktop DA1 có điểm vào riêng `main.py`.

## Kiến trúc và luồng dữ liệu

- Trình duyệt dùng Jinja, Bootstrap 5 và JavaScript để điều khiển webcam, gửi ảnh qua request cùng origin và hiển thị kết quả JSON. Chart.js hiển thị thống kê do server tính và openpyxl xuất Excel.
- Waitress phục vụ Flask. Blueprint xác thực request, CSRF và quyền. Service xử lý nghiệp vụ và giao dịch qua SQLAlchemy. Flask-Migrate quản lý SQLite. Phiên hiện hành được kiểm tra trong DB. Server dùng UTC cho timestamp và `Asia/Ho_Chi_Minh` cho ngày nghiệp vụ.
- Khi đăng ký, quản lý nhập hồ sơ và xác nhận đồng ý. Trình duyệt gửi các nhóm khung hình, backend lọc mẫu và chỉ lưu hồ sơ cùng vector đại diện khi đủ **20 ảnh hợp lệ**. Ảnh camera không được lưu theo luồng web.
- Adapter giải mã ảnh với Pillow và thực hiện hợp đồng BGR. MTCNN phát hiện khuôn mặt, InceptionResnetV1/VGGFace2 chạy trên PyTorch CPU để tạo embedding 512 chiều. Ngưỡng cosine kế thừa là **0,60**.
- Khi điểm danh tự động, server yêu cầu mặc định **ba khung liên tiếp** khớp cùng danh tính và revision trong phạm vi trạm. Server kiểm tra lại phiên, quyền và trạng thái ghi sau suy luận. Ràng buộc DB, giao dịch và khóa idempotency giữ mốc giờ và trạng thái của lượt hợp lệ đầu tiên.

## Hiệu năng đã đo

| Nguồn | Phép đo | Kết quả |
| --- | --- | --- |
| Báo cáo Automation | Waitress loopback với AI giả lập, trung vị từng chế độ | Local 19,4 ms, origin Ngrok 19,8 ms |
| Task 9, Docker mô phỏng Cloud cục bộ | 1 CPU, giới hạn 1.000.000.000 byte RAM, ảnh tổng hợp | Load 8,419 giây, trung vị nhánh NO_FACE 39,62 ms, embedding batch 4 là 243,10 ms, peak cgroup khoảng 459,4 MiB |
| Task 10, Railway | Một GET HTTPS cho mỗi endpoint, gồm kết nối và TLS | 334–545 ms |

Các số đo dùng điều kiện và tải khác nhau. Độ trễ AI đầu cuối trên Cloud, độ chính xác thực tế và năng lực tải đồng thời chưa được đo trong đợt này. [Automation](AUTOMATION_FINAL_REPORT.md) · [Task 9](CLOUD_FEASIBILITY_REPORT.md) · [Task 10](FINAL_TEST_REPORT.md)

## Phạm vi bàn giao

Bốn phương thức và đặc tính dữ liệu được mô tả trong [so sánh triển khai](DEPLOYMENT_COMPARISON.md). Bản demo phù hợp để trình bày luồng nghiệp vụ với phương án Local hoặc Docker Local dự phòng khi Cloud hết credit hoặc mất dữ liệu. Trước vận hành chính thức cần ưu tiên xử lý advisory, chống phát lại, đo độ chính xác, và xác minh lưu trữ cùng khôi phục. [Giới hạn](KNOWN_LIMITATIONS.md)
