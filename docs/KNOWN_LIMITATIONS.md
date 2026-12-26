# Giới hạn đã biết

- Railway dùng SQLite tạm trên filesystem của container. Việc restart, thay container hoặc redeploy có thể làm mất DB và cache model. Demo dùng một replica. Bản nháp đăng ký và tiến độ xác nhận khung hình ở RAM sẽ mất khi process dừng.
- Trial Railway cấp 5 USD một lần trong tối đa 30 ngày. Thời gian sử dụng thực tế phụ thuộc CPU, RAM và egress. Credit còn lại và chi phí sử dụng thuộc Dashboard. [Điều kiện Trial](https://docs.railway.com/pricing/free-plan)
- Chưa đo độ trễ Cloud khi đăng ký đủ 20 ảnh hoặc nhận diện đủ khung, p95, cold start và sức chịu tải. Số đo GET công khai và benchmark tổng hợp cục bộ được ghi riêng trong [báo cáo cuối](FINAL_TEST_REPORT.md).
- Báo cáo bảo mật trước ghi nhận advisory ở Pillow và PyTorch. Pipeline chặn EXIF, giới hạn upload và xác minh digest checkpoint để giảm bề mặt rủi ro. Cần duyệt nâng dependency và chạy lại hồi quy AI trước khi dùng ngoài phạm vi demo. Lịch sử Git và trạng thái repository GitHub chưa được kiểm trong đợt này.

- **Chưa có Liveness Detection.** Ảnh, video phát lại hoặc camera ảo có thể đánh lừa hệ thống. Điểm cosine 0,60 là ngưỡng kế thừa từ desktop. Độ chấp nhận nhầm và từ chối nhầm chưa được đo trên tập người thật.
- Quick Tunnel tạo URL HTTPS tạm cho demo. Task 10 chỉ mô phỏng Cloudflare tại Waitress loopback. Chưa có xác nhận webcam vật lý, hai máy vật lý, hai mạng hoặc HTTP/TLS qua Internet. [Tài liệu Quick Tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/)
- Kiểm tra EXIF hiện từ chối ảnh JPEG/PNG chứa metadata này. Dùng luồng camera trình duyệt hoặc loại metadata trước khi nhập ảnh cũ. Các dependency web còn advisory, xem [SECURITY_REVIEW.md](SECURITY_REVIEW.md).
- AI chạy CPU và chỉ xử lý một lượt tại mỗi tiến trình. Request gặp model bận nhận `503 AI_BUSY`; nút chấm công cho phép thử lại. SQLite dùng WAL và giao dịch ngắn, phù hợp cho tải demo. Cold-start AI có thể chậm hơn nhiều so với suy luận sau khi nạp trọng số.
- Thu hồi mẫu xóa embedding đang dùng. Bản sao lưu và ảnh desktop có vòng đời lưu giữ riêng. Bảo vệ chúng bằng quyền tệp Windows, và dùng quy trình sao lưu SQLite có tính tới WAL.
- Desktop đã được đối chiếu mã và kiểm thử khởi tạo. Luồng camera vật lý trên desktop vẫn cần một lượt kiểm tra trực tiếp.

