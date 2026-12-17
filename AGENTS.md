# Hướng dẫn phát triển DA1 và FaceTrack AI

Áp dụng cho toàn bộ dự án. Đọc [yêu cầu](REQUIREMENTS.md), [kiến trúc](ARCHITECTURE.md) và [phân tích hiện trạng](docs/CODEBASE_ANALYSIS.md) trước khi sửa luồng nghiệp vụ. Đối chiếu với [kế hoạch phát triển](docs/DEVELOPMENT_PLAN.md) và [kế hoạch kiểm thử](docs/TEST_PLAN.md) để xác định tiêu chí hoàn thành. Cây web trong tài liệu là thiết kế đích. Dùng cây tệp thực tế để xác định phần đã triển khai.

## Desktop và môi trường

- Giữ điểm vào `main.py` hoạt động với quy trình desktop hiện có. Không sửa `UI/`, `cam/`, `collector/`, `detector/`, `recognizer/` hoặc dữ liệu `data/faces/` khi nhiệm vụ web không yêu cầu. Dùng adapter ở `facetrack/ai/` và kiểm tra hợp đồng BGR tại biên.
- Giữ MTCNN và InceptionResnetV1/VGGFace2. Việc thay trọng số, kiến trúc hoặc tiền xử lý cần cập nhật version pipeline và kiểm thử đối sánh trước khi dùng với mẫu cũ.
- Web dùng venv và manifest riêng. Xác minh interpreter đang chạy và chạy `pip check` sau khi giải quyết phụ thuộc trong môi trường web. Không nâng cấp gói trong venv desktop khi phát triển web, không quét phần không liên quan của venv.
- Dùng checkpoint hợp lệ đã chuẩn bị khi chạy test AI tích hợp. Test thường dùng ảnh tổng hợp và giả lập kết quả suy luận. Không dùng ảnh người thật để seed hoặc chạy CI.

## Cấu trúc web

- Giữ một ứng dụng Flask với app factory và Blueprint theo nhóm trang. Route xử lý HTTP, phân quyền và nhập liệu. Service chịu trách nhiệm quy tắc nghiệp vụ và giao dịch. SQLAlchemy dùng migration cho thay đổi schema. Giữ truy vấn thống kê và lịch dùng chung quy tắc tính công.
- Dùng HTML/Jinja, Bootstrap 5 và JavaScript cho UI. Chart.js nhận dữ liệu thống kê từ server. Không đưa phân quyền hoặc quy tắc tính công xuống client làm nguồn quyết định.
- Dùng UTC cho mốc thời gian, `Asia/Ho_Chi_Minh` cho ngày công. Mọi thao tác chấm công lấy đồng hồ server. Chống trùng bằng ràng buộc DB, giao dịch và khóa idempotency.
- Mọi worker kiểm tra phiên hiện hành trong DB. Polling chỉ đồng bộ UI. Với mutation, giữ khóa và kiểm tra lại phiên/quyền theo kiến trúc, kể cả sau khi chạy AI. Không bật Remember Me.

## Bảo mật và kiểm thử thay đổi

- Hash mật khẩu bằng Werkzeug, lấy secret từ môi trường, bật CSRF cho các thao tác ghi. Kiểm tra vai trò và quyền sở hữu tại backend, kể cả endpoint JSON và export.
- Không lưu ảnh chấm công, embedding hoặc thông tin cá nhân trong static, log, fixture hay Git. Bảo vệ `data/`, `instance/`, bản sao lưu, checkpoint, file DB và `.env` qua ignore trước khi stage. File cấu hình mẫu chỉ chứa tên biến và giá trị giả.
- Dùng SQLite cục bộ cho phát triển, kiểm thử và demo. Giữ giao dịch `BEGIN IMMEDIATE` ngắn, chạy suy luận ngoài giao dịch. Với ghi song song, kiểm thử bằng kết nối SQLite độc lập. Nêu rõ phần chưa xác minh.
- Triển khai demo bằng Waitress loopback và Cloudflare Quick Tunnel theo Task 11. Giữ URL frontend tương đối, cookie Secure dưới HTTPS và CSRF cùng origin. Chỉ dùng hostname Quick Tunnel chính xác. Không tin proxy wildcard, bật CORS rộng, mở cổng nội bộ ra LAN/Internet hoặc mở Flask debug qua Tunnel.
- Cập nhật tài liệu và tiêu chí nghiệm thu liên quan khi thay đổi hợp đồng API, schema, phiên hoặc quy tắc nghiệp vụ. Chỉ triển khai phần được giao và giữ thay đổi có thể kiểm chứng.
