# Cloud Task 10 · Báo cáo tích hợp và hồi quy

Nhánh được xác nhận từ metadata workspace là `feature/cloud-deployment`. Phạm vi gồm app Flask, các launcher và entry point, AI adapter, dịch vụ nghiệp vụ, migration, test, Docker và tài liệu. Desktop giữ điểm vào riêng. Các kết quả dưới đây dùng dữ liệu tổng hợp; không chạy lệnh Git hoặc thay đổi Railway.

## Kiểm thử tự động

| Lần chạy chính thức | PASS | FAIL | SKIP | Thời gian |
| --- | ---: | ---: | ---: | ---: |
| Windows `.venv-web`, Python 3.11.9 | 103 | 0 | 0 | 104,230 giây |
| Docker Linux amd64, Python 3.11.18 | 103 | 0 | 0 | 86,072 giây |
| Tổng lượt thực thi của cùng một suite | 206 | 0 | 0 | |

Lệnh `python -B -m unittest discover -s tests -v` dùng SQLite thử nghiệm, ảnh tổng hợp và AI giả lập cho các ca nhận diện thành công. Container Linux dùng image Task 10.1, tắt mạng ngoài và mount riêng thư mục test ở chế độ chỉ đọc. `pip check` trên web venv đạt. Lần Windows ban đầu có bốn lỗi bind socket do sandbox (`WinError 10013`). Lần chạy đầy đủ với quyền loopback đạt và được dùng trong bảng.

| Nghiệp vụ | Bằng chứng trong suite |
| --- | --- |
| Super Admin, Manager, multi-tenant, Single Session | Đăng nhập, kiểm tra vai trò, đổi mật khẩu, thay phiên, hai thiết bị đồng thời, tenant scope cho hồ sơ, khuôn mặt, cấu hình, báo cáo và Excel |
| Đăng ký 20 ảnh | Đủ mẫu hợp lệ mới commit, replay, hủy, dữ liệu chéo đơn vị, lỗi transaction và chuyển sang sinh viên tiếp theo |
| Nhận diện và điểm danh tự động | Xác nhận nhiều khung cùng danh tính, kiểm tra quyền sau inference, trạm đóng, nhánh thủ công, hai trạm ghi đồng thời, giữ timestamp và trạng thái đầu |
| Lịch sử, thống kê, xóa và khôi phục | Báo cáo theo đơn vị, phạm vi Excel, xóa mềm, khôi phục, xung đột MSSV, purge có xác thực lại và giữ lịch sử |
| Local, Ngrok và Quick Tunnel | Waitress loopback thật, HTTPS và proxy headers mô phỏng tại origin, khóa host và CSRF |

Kiểm tra riêng trong Docker đạt migration DB trống tới `b2406e21c39a`, dùng lại volume từ container kế tiếp, snapshot SQLite Backup API và restore vào volume trống. Bản ghi tổng hợp giữ nguyên, integrity trả `ok`, không có vi phạm khóa ngoại. Phép thử này dùng ba volume riêng và dọn đúng các volume thử. Task 8 có thêm bằng chứng về Compose restart/recreate, nâng cấp dữ liệu từ revision cũ, hồ sơ, embedding và thống kê sau restore. [Báo cáo lưu trữ](DOCKER_STORAGE_REPORT.md)

## Railway Cloud

| GET công khai | HTTPS | HTTP | Tổng thời gian một lượt |
| --- | --- | ---: | ---: |
| `/healthz` | Chứng chỉ hợp lệ | 200 | 545,166 ms |
| `/readyz/ai` | Chứng chỉ hợp lệ | 200 | 350,307 ms |
| `/login` | Chứng chỉ hợp lệ | 200 | 334,152 ms |

Lượt GET xác minh tiếp theo trả `{"status":"ok"}` và `{"status":"ready"}`. Cookie phiên của GET trang đăng nhập có Secure, HttpOnly, SameSite=Lax và không có thuộc tính Domain. Tổng thời gian do curl đo gồm kết nối và TLS. Mỗi số trong bảng là một lượt đo, chưa đủ để tính phân vị hoặc đánh giá suy luận. Không gửi POST, chạy tải, tạo tài nguyên hoặc thay cấu hình.

Theo người dùng, deployment ACTIVE, tạo Super Admin và đăng nhập thành công, webcam, nhận diện và điểm danh tự động đã thành công lần đầu. Đợt rà soát độc lập xác nhận các endpoint công khai. E2E Cloud với đủ 20 ảnh, tenant, phiên, phục hồi Cloud, thiết lập Dashboard, revision triển khai, tài nguyên và credit còn lại chưa được kiểm trực tiếp.

## Bảo mật và cấu hình

| Hạng mục | Kết quả rà soát |
| --- | --- |
| Secret và mật khẩu | Cloud yêu cầu secret riêng từ môi trường có ít nhất 32 ký tự. Local và Ngrok lấy secret từ môi trường hoặc `.env`. Docker tạo secret cục bộ tại volume. Werkzeug băm mật khẩu, Flask-Login tắt Remember Me. Giá trị secret thực tế nằm ngoài phạm vi báo cáo. |
| CSRF, cookie và origin | Flask-WTF áp dụng toàn app. Kiểm thử mutation thiếu token, luồng phiên và host trên origin. Local/Docker dùng loopback HTTP. Ngrok và Railway dùng Secure. Cloud dùng HTTPS ở WSGI và bỏ forwarded headers chưa tin cậy. Host healthcheck chỉ được truy cập `/healthz`. |
| Quyền API và tenant | Backend kiểm quyền truy cập, scope tổ chức và trạng thái phiên. Fixture kiểm tra truy cập chéo trên dữ liệu, mẫu, báo cáo, export và thao tác ghi. |
| Cây mã, ignore và image | Rà quy tắc loại secret, DB, dữ liệu, checkpoint và backup khỏi Git. Quét mẫu token GitHub, khóa AWS và private key phổ biến trên cây mã đã lọc, không có kết quả khớp. Docker dùng allowlist, chạy UID 10001. Image kiểm thử dùng Torch 2.6.0+cpu, không phát hiện các loại tệp nhạy cảm đã kiểm trong `/app`, `/models`; hai thư mục dữ liệu runtime trống. |
| Lịch sử và GitHub | Chưa kiểm file tracked, lịch sử commit, quyền repo hoặc secret scanning trên GitHub theo yêu cầu xác nhận trước thao tác Git. Kết quả quét cây hiện tại không bao phủ các nguồn đó. |

## Phát hiện và quyết định bàn giao

- Advisory hiện hữu của Pillow và PyTorch được ghi nhận trong báo cáo trước. File manifest vẫn ghim các phiên bản đó. Biện pháp hiện tại gồm giới hạn upload, chặn EXIF và kiểm tra SHA-256 cố định của checkpoint. `pip check` chỉ xác nhận tương thích phụ thuộc. Chưa chạy lại audit advisory. [Rà soát bảo mật](SECURITY_REVIEW.md)
- Ngrok phụ thuộc hostname trong mã. Cloud bỏ forwarded headers nên cần kiểm tra thực tế cách ingress tác động đến rate limit theo IP trước khi dùng nhiều người. `/healthz` kiểm được truy cập bảng Alembic; migration thật chạy ở startup. Chưa đo hành vi dưới tải Cloud.
- SQLite Cloud và cache model nằm trên filesystem tạm. Docker Local có bằng chứng khôi phục, còn độ bền và phục hồi Cloud chưa được chứng minh. Khả năng chống ảnh hoặc video phát lại và độ chính xác trên người thật chưa được đánh giá.
- Mã ứng dụng và cấu hình triển khai không được sửa trong đợt này. Bản sửa Dockerfile Task 10.1 đã được kiểm build riêng và được dùng để chạy test Linux. Tài liệu Cloud trước đây ghi chưa có URL đã được cập nhật.
- **Sẵn sàng nộp và demo DA1** trong phạm vi được mô tả, với Local hoặc Docker Local dự phòng. **Chưa đủ căn cứ duyệt merge vào main** cho bản công khai lâu dài. Cần duyệt thay đổi Git và lịch sử, quyết định xử lý advisory, xác nhận tiêu chí dữ liệu tạm và nghiệm thu Cloud phù hợp với phạm vi phát hành.
