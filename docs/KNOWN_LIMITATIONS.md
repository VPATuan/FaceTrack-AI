# Giới hạn đã biết

- **Chưa có Liveness Detection.** Ảnh, video phát lại hoặc camera ảo có thể đánh lừa hệ thống. Điểm cosine 0,60 là ngưỡng kế thừa từ desktop. Độ chấp nhận nhầm và từ chối nhầm chưa được đo trên tập người thật.
- Quick Tunnel tạo URL HTTPS tạm cho demo. Task 10 chỉ mô phỏng Cloudflare tại Waitress loopback. Chưa có xác nhận webcam vật lý, hai máy vật lý, hai mạng hoặc HTTP/TLS qua Internet. [Tài liệu Quick Tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/)
- Kiểm tra EXIF hiện từ chối ảnh JPEG/PNG chứa metadata này. Dùng luồng camera trình duyệt hoặc loại metadata trước khi nhập ảnh cũ. Các dependency web còn advisory, xem [SECURITY_REVIEW.md](SECURITY_REVIEW.md).
- AI chạy CPU và chỉ xử lý một lượt tại mỗi tiến trình. Request gặp model bận nhận `503 AI_BUSY`; nút chấm công cho phép thử lại. SQLite dùng WAL và giao dịch ngắn, phù hợp cho tải demo. Cold-start AI có thể chậm hơn nhiều so với suy luận sau khi nạp trọng số.
- Thu hồi mẫu xóa embedding đang dùng. Bản sao lưu và ảnh desktop có vòng đời lưu giữ riêng. Bảo vệ chúng bằng quyền tệp Windows, và dùng quy trình sao lưu SQLite có tính tới WAL.
- Desktop đã được đối chiếu mã và kiểm thử khởi tạo. Luồng camera vật lý trên desktop vẫn cần một lượt kiểm tra trực tiếp.

