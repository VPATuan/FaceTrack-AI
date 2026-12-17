# Task 10 · Rà soát bảo mật

Phạm vi là mã FaceTrack AI, môi trường web và cấu hình Waitress local. Thử nghiệm ghi dữ liệu dùng SQLite cô lập và ảnh tổng hợp. Root DA1 hiện không có metadata Git, nên việc kiểm tra quy tắc ignore dùng repository tạm chứa các tệp giả lập.

| Hạng mục | Kết quả và thay đổi |
| --- | --- |
| Mật khẩu và phiên | Werkzeug lưu hash. Cookie trước đăng nhập không thừa hưởng phiên. Token ngẫu nhiên chỉ được lưu dạng digest trong DB. Kiểm thử đăng nhập thay thế phiên, Logout, đổi mật khẩu và khóa tài khoản. Tunnel từ chối secret ngắn hơn 32 byte. |
| Cookie và origin | Cấu hình Tunnel đòi hostname chính xác, request HTTPS qua loopback và IP do Cloudflare cung cấp. Waitress chỉ nhận `X-Forwarded-Proto` từ loopback và bỏ header forward còn lại. Cookie host-only có `Secure`, `HttpOnly`, `SameSite=Lax`. Không bật CORS. HTTPS được mô phỏng tại origin bằng header hợp lệ. |
| CSRF và XSS | Flask-WTF chặn mutation thiếu token/sai Referer. Kiểm thử tên có markup trên trang Employee và Admin. Bổ sung CSP cùng origin, khóa nhúng khung, `Referrer-Policy: same-origin`, quyền camera cho origin hiện tại và `nosniff` cho cả static. |
| SQL và IDOR | Kiểm tra chuỗi có dấu nháy và ký tự wildcard được xử lý như dữ liệu. Các route đọc/ghi, bảng lịch sử và XLSX dùng scope theo vai trò/tài khoản. |
| Upload | JPEG/PNG tĩnh tối đa 2 MiB và 2 megapixel mỗi ảnh, toàn request tối đa 7 MiB. Bổ sung chặn EXIF JPEG và các dạng lưu EXIF trong PNG trước khi Pillow đọc ảnh. Ảnh chụp canvas của web vẫn đi trực tiếp vào pipeline RGB → BGR. |
| Riêng tư | Đường dẫn DB, ảnh và checkpoint nằm ngoài static. Chín đường dẫn nhạy cảm giả lập được Git bỏ qua, `.env.example` vẫn có thể theo dõi. Secret local đạt điều kiện chiều dài và giá trị không xuất hiện trong log kiểm tra. Không có lịch sử Git trong DA1 để audit file từng được commit. |
| Giới hạn tài nguyên | Bộ đếm login và xác minh nằm trong SQLite, dùng chung giữa kết nối. AI có khóa suy luận. Kiểm thử lỗi giữa hai thao tác ghi xác nhận SQLite rollback cả bản ghi công và biên nhận. |

## Dependency cần xử lý trước khi mở URL công khai

- `pip check` không phát hiện xung đột. `pip-audit` trên web venv phát hiện **97 mục advisory** thuộc 3 gói. Pillow 11.3.0 có 76 mục, pip 24.0 có 12 mục và setuptools 65.5.0 có 9 mục. Hai wheel CPU của torch và torchvision không có bản trùng tên phiên bản trên PyPI nên công cụ bỏ qua. Số mục advisory là kết quả so khớp package, còn khả năng tiếp cận từng điểm lỗi phụ thuộc cách ứng dụng dùng thư viện.
- Pillow 11.3.0 bị ảnh hưởng bởi lỗi EXIF có thể đến từ JPEG/PNG. Chặn metadata làm giảm bề mặt của đường dẫn đã biết. Bản vá upstream là Pillow 13.0.0. Nên kiểm thử lại JPEG/PNG và pipeline AI sau cập nhật. [Advisory Pillow](https://github.com/python-pillow/Pillow/security/advisories/GHSA-wqgw-9xfh-qf2g)
- PyTorch 2.6 CPU bị ảnh hưởng bởi advisory về checkpoint ngay cả khi bật `weights_only=True`. Web không có chức năng upload trọng số và kiểm tra SHA-256 cố định trước khi nạp checkpoint từ vùng cục bộ. Bản vá upstream cho advisory này có từ 2.10.0. Chọn cặp torch/torchvision CPU tương thích và đối chiếu advisory của phiên bản định cài. [Advisory PyTorch](https://github.com/pytorch/pytorch/security/advisories/GHSA-63cw-57p8-fm3p) · [Cặp phiên bản PyTorch](https://pytorch.org/get-started/previous-versions/)
- Werkzeug đã cài 3.1.9 và được ghim trong `requirements.txt` để môi trường tạo mới giữ bản vá xử lý tên thiết bị đặc biệt trên Windows. [Advisory Werkzeug](https://github.com/pallets/werkzeug/security/advisories/GHSA-g6x2-hccm-hh4m)
- Automatic approval review từ chối thao tác nâng cấp Pillow và cặp PyTorch/torchvision trong môi trường web vì rủi ro tương thích dịch vụ/mô hình. Cần người dùng cho phép cập nhật dependency web, xác minh trên môi trường cô lập rồi chạy lại audit, kiểm thử mô hình và hồi quy trước Task 11. Các gói cài đặt pip/setuptools cũng cần cập nhật và kiểm tra lại. Interpreter desktop giữ bộ gói riêng.

**Kết luận:** Có thể tiếp tục kiểm thử local. Việc mở URL công khai còn phụ thuộc vào xử lý dependency và các bài nghiệm thu phần cứng, HTTPS thực tế. Hệ thống chưa có Liveness Detection.
