# Kiến trúc FaceTrack AI

Các yêu cầu và quy tắc tính công nằm trong [REQUIREMENTS.md](REQUIREMENTS.md). Pipeline hiện tại được mô tả trong [CODEBASE_ANALYSIS.md](docs/CODEBASE_ANALYSIS.md).

## 1. Kiến trúc và bố trí mã

```mermaid
flowchart LR
    B[Trình duyệt · HTML, Bootstrap 5, JavaScript, Chart.js]
    P[Cloudflare Quick Tunnel · URL HTTPS tạm]
    C[cloudflared trên Windows · kết nối đi ra]
    F[Waitress loopback · Flask, Flask-Login, CSRF]
    S[Dịch vụ · Phiên, chấm công, báo cáo, quản trị]
    A[AI nội bộ · MTCNN, InceptionResnetV1]
    D[(SQLite · tệp trên máy Windows)]
    B --> P --> C --> F --> S
    S --> A
    S --> D
```

Flask render Jinja và cung cấp JSON cùng origin cho camera, polling và biểu đồ. JavaScript lấy đường dẫn tương đối từ `url_for` với giá trị mặc định nội bộ. CORS không cần bật. SQLAlchemy quản lý truy vấn và giao dịch trên tệp SQLite cục bộ. Flask-Migrate/Alembic quản lý lược đồ. Waitress chạy một tiến trình, sáu luồng trên `127.0.0.1:8080`. Cloudflare cung cấp HTTPS công khai và `cloudflared` chuyển tiếp HTTP qua loopback trên cùng máy. Người dùng ở mạng khác truy cập URL demo khi cả hai tiến trình và kết nối Internet còn hoạt động. [Cloudflare Quick Tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/)

```text
DA1/
├── main.py, UI/, cam/, collector/, detector/, recognizer/  # Desktop hiện có
├── data/faces/                                          # Mẫu desktop riêng tư
├── facetrack/
│   ├── __init__.py, config.py, extensions.py             # create_app, cấu hình, tiện ích Flask
│   ├── blueprints/                                      # auth, dashboard, attendance, history, admin
│   ├── models/                                          # SQLAlchemy
│   ├── services/                                        # phiên, chấm công, lịch, thống kê, quản trị
│   ├── ai/                                              # adapter nhận ảnh và xác minh/đăng ký
│   ├── templates/                                       # Jinja, layout chung và năm trang
│   └── static/                                          # CSS, JS, Bootstrap 5, Chart.js
├── migrations/
├── tests/                                               # unit, integration, e2e
├── instance/                                            # SQLite và dữ liệu chạy cục bộ
├── wsgi.py
├── requirements.txt, requirements-ai.txt
└── docs/
```

Cây trên là cấu trúc dự kiến. Web dùng môi trường và dependency manifest riêng, giữ nguyên cách chạy `main.py` và `.venv` desktop. Kiểm tra tổ hợp Torch, OpenCV và NumPy trên môi trường web trước khi chốt phiên bản. Chuẩn bị sẵn checkpoint VGGFace2 ở cache riêng của triển khai. Nạp AI một lần mỗi tiến trình, giới hạn suy luận đồng thời và trả 503 khi dịch vụ AI chưa sẵn sàng hoặc quá tải. Trang đọc vẫn hoạt động khi AI lỗi. Mọi tiến trình dùng chung database và secret cấu hình theo môi trường. Không có session hay dữ liệu công cần đồng bộ qua RAM của worker.

## 2. Lược đồ dữ liệu

ID dùng số nguyên hoặc UUID nhất quán theo từng bảng. Dùng ràng buộc NOT NULL cho trường bắt buộc. SQLite lưu mốc thời gian qua lớp ánh xạ chuẩn hóa UTC và khôi phục timezone khi đọc. Ngày công là `DATE`, giờ cấu hình là giờ địa phương. Dùng `zoneinfo` với `Asia/Ho_Chi_Minh` và dữ liệu tz trong môi trường Windows.

| Bảng | Các trường chính | Khóa và ràng buộc |
| --- | --- | --- |
| `users` | `id, username_normalized, password_hash, role, is_active, must_change_password, login_generation, created_at_utc` | PK `id`, UNIQUE tên đăng nhập chuẩn hóa. CHECK vai trò `admin/employee`. `login_generation` tăng mỗi lần phát hành phiên. |
| `employees` | `id, user_id, employee_code, display_name, start_date, end_date` | FK `user_id → users`, UNIQUE `user_id` và `employee_code`. Khoảng làm việc bao gồm cả hai biên, `end_date` có thể rỗng. |
| `active_sessions` | `user_id, token_digest, created_at_utc, expires_at_utc` | PK và FK `user_id → users`. Một hàng tối đa cho mỗi tài khoản, token digest UNIQUE. |
| `login_attempts` | `key, window_end, count` | PK `key`. Khóa HMAC theo cửa sổ và IP hoặc tên đăng nhập đã chuẩn hóa. Dùng chung giữa các worker. |
| `face_profiles` | `employee_id, revision_id, embedding_blob, model_id, pipeline_version, sample_count, enrolled_at_utc, enrolled_by_user_id` | PK và FK `employee_id → employees`, FK người đăng ký. UNIQUE `revision_id`, phát UUID mới mỗi lần đăng ký. Mỗi người có tối đa một mẫu đang dùng. Vector float32 little-endian 512 chiều, đúng 2048 byte trước mã hóa tầng lưu trữ. |
| `work_schedules` | `id, effective_from, weekday_mask, start_local, end_local, lunch_start_local, lunch_end_local, late_grace_minutes, early_grace_minutes, created_by_user_id` | UNIQUE `effective_from`. CHECK giờ và khoảng nghỉ hợp lệ. Lịch theo phiên bản, khoảng nghỉ có thể để trống. Khi chưa có lịch cấu hình, dùng ca mặc định 08:00–17:00, nghỉ 12:00–13:00, thứ Hai đến thứ Sáu. |
| `calendar_exceptions` | `work_date, label, created_by_user_id` | PK `work_date`. Mỗi hàng đánh dấu ngày nghỉ đơn vị. |
| `attendance_days` | `id, employee_id, work_date, schedule_id, check_in_utc, check_out_utc` | UNIQUE `(employee_id, work_date)`. FK nhân viên và lịch. `schedule_id` rỗng đánh dấu ca mặc định cố định của Task 06. Check-in bắt buộc. Check-out có thể rỗng, nếu có phải sau Check-in. |
| `attendance_requests` | `employee_id, request_key, action, session_digest, attendance_day_id, recorded_at_utc, similarity` | PK `(employee_id, request_key)`. FK nhân viên và ngày công. Lưu biên nhận cùng giao dịch với bản ghi công. Chỉ cùng phiên và cùng thao tác mới được đọc lại biên nhận qua endpoint ghi. |
| `admin_audit_events` | `id, actor_user_id, target_type, target_id, action, created_at_utc` | FK Admin thực hiện, index theo thời gian. Nhật ký cho đổi vai trò/trạng thái, đặt lại mật khẩu, thay/thu hồi mẫu và sửa lịch. Không ghi mật khẩu, ảnh hoặc vector. |

Tài khoản bị khóa được giữ lại để bảo toàn lịch sử. Vô hiệu hóa truy cập và ngày kết thúc làm việc là hai thao tác có ý nghĩa riêng. Mẫu khuôn mặt có thể xóa riêng. Lịch mới và ngày nghỉ ngoại lệ áp dụng từ ngày tương lai, phiên bản đã hiệu lực giữ nguyên. Chọn phiên bản lịch mới nhất có ngày hiệu lực không sau ngày công. Việc đóng hồ sơ dùng ngày kết thúc hiện tại hoặc tương lai, tránh thay đổi báo cáo đã chốt. Chi tiết ngày và tổng hợp dùng chung hàm tính công. Với ngày chưa có bản ghi công, tạo kết quả khi đọc bằng lịch đơn vị và khoảng làm việc. Không cần tác vụ nền ghi hàng vắng mặt. Giới hạn mỗi truy vấn đồng bộ tối đa một năm, phân trang danh sách.

## 3. Phiên và phân quyền

1. `POST /login` kiểm tra CSRF, giới hạn thử và dùng Werkzeug để kiểm tra hash. Lỗi xác thực trả thông báo chung. Chuẩn hóa tên đăng nhập trước truy vấn. Sau bước kiểm tra mật khẩu, giao dịch xác nhận lại tài khoản và hash hiện hành trước khi phát hành phiên.
2. Mở giao dịch ghi SQLite và đọc lại `users` theo ID, tạo token ngẫu nhiên 256 bit, chỉ lưu SHA-256 của token vào `active_sessions` qua insert hoặc update. Hạn phiên tuyệt đối đề xuất 8 giờ. Sau commit, xóa trạng thái cookie phiên cũ của trình duyệt hiện tại, thiết lập Flask-Login với `remember=False`, ghi token mới vào cookie phiên được ký và phát hành lại CSRF. Cookie chỉ chứa thông tin phiên tối thiểu. Login commit sau cùng là phiên hợp lệ duy nhất.
3. Với mọi request bảo vệ, đọc tài khoản và phiên từ DB chính. Kiểm tra tài khoản hoạt động, hết hạn, so sánh digest constant-time và lấy vai trò hiện hành từ DB. Trang HTML điều hướng tới Login. API trả 401 có mã `SESSION_INVALID`. Vai trò sai, quyền sở hữu sai hoặc chưa đổi mật khẩu bắt buộc trả 403. Tài khoản cần đổi mật khẩu chỉ được dùng trang đổi mật khẩu trong Login, trạng thái phiên và logout. Đổi hoặc đặt lại mật khẩu, đổi vai trò hay khóa tài khoản thu hồi phiên theo giao dịch.
4. Layout xác thực gọi `GET /api/session/status` ngay lúc mở, mỗi 5 giây khi tab đang hiển thị và khi quay lại tab. Không chồng request, dùng `Cache-Control: no-store`. Khi API báo 401, dừng polling và chuyển về Login. Nếu thế hệ phiên trong cookie cũ hơn thế hệ trong DB, server trả `SESSION_REPLACED` và Login hiển thị “Tài khoản của bạn đã được đăng nhập trên một thiết bị khác.” Timeout hoặc mất mạng được thử lại. Backend thu hồi quyền ngay tại commit, còn thời điểm UI chuyển trang phụ thuộc kết nối và lịch chạy của trình duyệt.
5. Logout chỉ xóa hàng phiên nếu digest khớp. Request đăng xuất của cookie cũ không thể xóa phiên mới. Với thao tác ghi, kiểm tra lại phiên và vai trò trong giao dịch ngay trước khi ghi. Admin kiểm tra lại cả người thực hiện lẫn tài khoản đích trong giao dịch.

Launcher Waitress bật WAL một lần trước khi nhận request. Mỗi kết nối SQLite bật foreign keys và chờ khóa tối đa 5 giây. Vùng ghi sử dụng `BEGIN IMMEDIATE` trước khi đọc lại dữ liệu cần bảo vệ. SQLite chỉ có một giao dịch ghi tại một thời điểm. Giữ giao dịch ngắn, chạy AI ngoài giao dịch và kiểm thử cạnh tranh qua các kết nối độc lập. [SQLite Transactions](https://www.sqlite.org/lang_transaction.html) · [SQLite WAL](https://www.sqlite.org/wal.html)

## 4. Camera, đăng ký mẫu và xác minh

1. Khi người dùng bấm mở camera, JavaScript gọi `getUserMedia` với video, hiển thị preview và tạo ảnh JPEG từ canvas khi người dùng chọn thao tác. Trình duyệt gửi một ảnh qua HTTPS, không truyền cả video. Dừng track khi rời trang, dừng camera hoặc mất phiên. Triển khai truy cập từ máy khác phải có HTTPS để trình duyệt cấp quyền camera. [MDN getUserMedia](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia)
2. Backend kiểm tra quyền, CSRF và giới hạn trước suy luận. Tối đa 2 MiB và 2 megapixel mỗi ảnh, 7 MiB cho request đăng ký 3 ảnh. Task 10 chặn metadata EXIF trong JPEG/PNG trước khi giải mã, kiểm tra định dạng và kích thước ảnh. Giải mã ảnh màu 8 bit thành BGR. `FaceDetector.detect` và `FaceRecognizer.get_embedding` đều nhận BGR. Cắt hộp đã clamp, yêu cầu đúng một mặt với vùng hợp lệ và độ tin cậy > 0,90. Đánh giá lại ngưỡng chất lượng trên thiết bị demo.
3. Chạy MTCNN và InceptionResnetV1/VGGFace2 bằng adapter import lớp hiện có, với trọng số local xác minh SHA-256 và tải một lần mỗi worker. Không gọi webcam, `load_known_faces` hay `recognize` của desktop ở đường xử lý web. Admin chọn hồ sơ đích và lấy 3 ảnh trực tiếp khi nhân viên có mặt. Lấy trung bình rồi chuẩn hóa L2, lưu mẫu có phiên bản và thay/thu hồi qua giao dịch có audit. Có CLI nhập mẫu desktop theo ánh xạ được xác nhận thủ công, dùng ảnh đã cắt và chuyển màu nhất quán.
4. Lấy mẫu của Employee từ phiên server. Tính dot product trên hai vector đơn vị. Giữ 0,60 từ desktop và kiểm thử tại ngưỡng cùng hai phía. Cần đo chấp nhận nhầm và từ chối nhầm trên người thật trước khi dùng chấm công. Ảnh chỉ tồn tại trong RAM trong vòng đời request. UI nhận trạng thái và điểm cosine của lần so sánh 1:1 với chính tài khoản. Không trả vector, điểm hoặc danh tính tài khoản khác.
5. Chỉ chạy một yêu cầu suy luận mỗi tiến trình qua khóa nội bộ. Yêu cầu gặp model bận nhận 503. Đưa suy luận ra ngoài giao dịch DB. Khi ghi hoặc xác nhận kết quả, đọc lại phiên và `revision_id` trong vùng giao dịch SQLite. Chấm công cũng kiểm tra kỳ làm việc và lịch hiện hành. Nếu mẫu bị thay hoặc thu hồi trong lúc suy luận, từ chối và yêu cầu chụp lại.

Không có Liveness Detection trong MVP. Ảnh phù hợp với mẫu chỉ cho biết mức tương đồng. Ảnh, video phát lại và nguồn camera ảo vẫn có thể vượt qua kiểm tra. Giám sát đăng ký và giới hạn lượt thử giúp giảm lạm dụng, chưa xác thực được người thật.

## 5. Giao dịch Check-in và Check-out

1. Client tạo UUID cho `Idempotency-Key` và giữ nguyên khi thử lại cùng thao tác. Kiểm tra phiên trước khi tra khóa. Biên nhận cùng phiên/thao tác trả mốc UTC đã ghi, kể cả qua nửa đêm. Mã đã dùng cho thao tác hoặc phiên khác trả 409. Retry biên nhận chỉ đọc kết quả cũ.
2. Endpoint Check-in/Check-out tự xác minh ảnh cho đúng thao tác trong request. Kết quả chỉ dùng nội bộ trong request đó, tối đa 30 giây và trong cùng ngày địa phương. Sau khi AI đạt, bắt đầu giao dịch ghi SQLite và kiểm tra lại quyền, phiên, hồ sơ, mẫu và biên nhận. Lấy mốc UTC từ đồng hồ server sau khi giao dịch bắt đầu và đổi sang ngày công Việt Nam. Bỏ qua ID nhân viên và thời gian do client gửi.
3. Check-in tạo hàng ngày công nếu chưa có. Check-out cập nhật hàng đã có Check-in bằng điều kiện `check_out_utc IS NULL` và mốc mới lớn hơn Check-in. Cặp UNIQUE và điều kiện cập nhật là lớp bảo vệ chống ghi hai lần. Cùng thao tác với khóa khác sau khi đã ghi trả 409. Nếu DB báo vi phạm ràng buộc, rollback trước khi tra biên nhận hoặc trả xung đột.
4. Ghi biên nhận và ngày công trong một giao dịch. Trả 201 khi ghi mới, 200 khi phát lại kết quả. Phiên cũ đang chờ suy luận mà bị thu hồi trước khi giao dịch ghi bắt đầu không thể ghi. Một giao dịch đã commit trước khi login mới vẫn có giá trị.
5. Hàm trạng thái ngày tính vắng sau cuối ca nếu là ngày làm việc thuộc thời gian làm việc của nhân viên. Thiếu Check-out chỉ xuất hiện sau khi ngày đã qua. Tổng phút làm việc là khoảng giữa hai mốc trừ phần giao với nghỉ trưa, tính theo lịch gắn với bản ghi.

## 6. Hợp đồng HTTP

| Phương thức và đường dẫn | Quyền và hợp đồng chính |
| --- | --- |
| `GET /login`, `POST /login` | Trang công khai, form có CSRF. Đăng nhập thành công chuyển 303 tới Dashboard hoặc bước đổi mật khẩu. |
| `POST /logout`, `GET/POST /account/password` | Đổi mật khẩu yêu cầu phiên hiện hành và mật khẩu hiện tại. POST có CSRF, thu hồi phiên và chuyển về Login sau khi đổi mật khẩu. Logout với cookie cũ chỉ dọn cookie của thiết bị đó. |
| `GET /dashboard`, `/attendance`, `/history`, `/administration` | Jinja. Attendance dành cho Employee, Administration dành cho Admin. Dashboard và History theo vai trò. |
| `GET /api/session/status` | 200 khi phiên hợp lệ, 401 khi không hợp lệ. Cho phép truy cập khi đang chờ đổi mật khẩu. |
| `GET /api/dashboard?month=&employee_id=` | Thống kê tháng `YYYY-MM`, chuỗi tuần trong tháng và chuỗi tháng trong năm, hoạt động gần đây. Chỉ Admin được chọn `employee_id`. |
| `GET /api/attendance/today` | Employee. Trạng thái ca hôm nay, mốc đã ghi, hành động đang khả dụng. |
| `POST /api/attendance/verify-face` | Employee. Multipart `image` và `X-CSRFToken`. Trả `verified, similarity, threshold, message` khi có kết quả cosine. Khớp trả 200, không khớp trả 422. Endpoint xác minh chưa ghi công. |
| `POST /api/attendance/check-in`, `POST /api/attendance/check-out` | Employee. Multipart `image`, `X-CSRFToken`, `Idempotency-Key`. JSON trả `action, work_date, recorded_at_utc, verified, similarity, threshold, today`. Mã trạng thái 201 khi ghi, 200 khi đọc lại biên nhận. |
| `GET /api/history` | Nhận `month`, `year` hoặc cặp `from/to`, cùng `page`. Trả bản ghi hoặc trạng thái ngày theo kỳ, gồm ngày vắng. Chỉ Admin được chọn `employee_id`. |
| `GET /api/history/calendar` | Dùng chung kỳ lọc với History. `calendar=YYYY-MM` chọn tháng cần hiển thị trong kỳ. Admin xem lịch tổng hợp hoặc một nhân viên, Employee xem lịch cá nhân. |
| `GET/POST /api/admin/users`, `PATCH /api/admin/users/<id>` | Admin. Danh sách phân trang, `q` tìm tên, mã hoặc username, trả cờ `face_registered`. Tạo tài khoản và hồ sơ trong một giao dịch. Đổi username, khóa tài khoản hoặc đặt lại mật khẩu thu hồi phiên. Ngày bắt đầu sau lần chấm công đầu tiên bị từ chối. |
| `POST /api/admin/users/<id>/reset-password` | Admin. Nhập mật khẩu tạm qua form, bắt buộc đổi ở lần đăng nhập tiếp theo và thu hồi phiên hiện hành. |
| `POST/DELETE /api/admin/employees/<id>/face-profile` | Admin. Đăng ký/thay với multipart `images` hoặc thu hồi mẫu. Chỉ UI quản trị thấy tình trạng đã đăng ký và metadata cần thiết. |
| `GET/POST /api/admin/work-schedules`, `GET/POST /api/admin/calendar-exceptions`, `DELETE /api/admin/calendar-exceptions/<date>` | Admin. Lịch tạo mới có `effective_from`, giờ ca, giờ nghỉ và mảng `weekdays` từ 0 (thứ Hai) đến 6 (chủ nhật). Chỉ nhận ngày từ ngày mai theo giờ Việt Nam. Lịch đã lưu giữ nguyên. Ngày nghỉ có thể thêm hoặc bỏ trong tương lai. |
| `GET /api/admin/audit` | Admin. Nhật ký phân trang gồm tác nhân, thao tác, đối tượng và mốc giờ Việt Nam. Nhật ký do backend ghi cùng giao dịch với thay đổi. |
| `GET /api/history/export.xlsx` | Employee hoặc Admin. Xuất XLSX theo toàn bộ kỳ và phạm vi của History, tối đa 25.000 dòng mỗi lần. |

Kỳ `from/to` là ngày địa phương, hai biên bao gồm. API bảo vệ trả lỗi JSON dạng `{"error":{"code":"...","message":"..."}}`. Dùng 400 cho dữ liệu hoặc CSRF không hợp lệ, 401 cho phiên, 403 cho quyền, 409 cho trạng thái nghiệp vụ xung đột, 413 cho kích thước, 422 cho ảnh hoặc mặt không đạt, 429 cho giới hạn thử và 503 cho dịch vụ tạm bận. Qua lớp kiểm tra phiên và CSRF trước mọi mutation. Endpoint đọc không đổi dữ liệu nghiệp vụ.

## 7. Bảo mật và vận hành

- Launcher `python -m facetrack.serve` tắt debug và khóa database SQLite. `SECRET_KEY` lấy từ môi trường và `FACETRACK_TUNNEL_HOST` phải khớp chính xác hostname được cấp. Waitress chỉ tin `X-Forwarded-Proto` từ một hop loopback và xóa các header forward khác. Ứng dụng chỉ nhận request từ loopback có scheme HTTPS đã được Waitress xử lý và có `CF-Connecting-IP` hợp lệ. Các tiến trình cục bộ có quyền truy cập cổng origin thuộc ranh giới tin cậy. Không bind ra LAN, mở cổng router hoặc nối nhiều proxy vào origin này. [Waitress reverse proxy](https://docs.pylonsproject.org/projects/waitress/en/stable/reverse-proxy.html) · [Cloudflare HTTP headers](https://developers.cloudflare.com/fundamentals/reference/http-headers/)
- Cookie host-only có `Secure`, `HttpOnly`, `SameSite=Lax`. Flask-WTF giữ kiểm tra CSRF và HTTPS Referer cùng origin. Waitress giới hạn body 7 MiB và giữ request body trong RAM trong phạm vi giới hạn. SQLite, ảnh desktop, embedding, cache AI, `.env` và bản sao lưu chỉ lưu cục bộ ngoài static. Ảnh web đi qua Tunnel tới máy Windows để suy luận, không gửi cho dịch vụ AI ngoài.
- Login và xác minh dùng giới hạn hiện có theo tài khoản/IP, trả 429 cùng `Retry-After`. Chế độ Tunnel lấy IP từ `CF-Connecting-IP` sau khi xác minh origin. Giữ khóa nội bộ của AI để từ chối tác vụ song song khi model bận.
- Admin tạo qua CLI. Dùng quyền tệp Windows cho database và bản sao lưu. Khi sao lưu trong lúc có WAL, dùng SQLite Backup API hoặc dừng cả dịch vụ và bảo đảm checkpoint trước khi sao chép. Khi phục hồi snapshot, xóa phiên đang lưu hoặc xoay secret để phiên cũ không sống lại.
- Dashboard, History và Excel đọc lịch theo phiên bản, ngày nghỉ và các mốc UTC từ SQLite rồi áp dụng `DayState.summary()`. Nhân viên đang hoạt động hôm nay là hồ sơ còn trong kỳ làm việc có tài khoản đang mở. Ca đủ điều kiện tính chuyên cần là ca đã kết thúc sau khi loại ngày nghỉ và ngoài kỳ làm việc. Biểu đồ nhóm theo số lần xuất hiện của từng trạng thái, không chồng cột để tránh cộng trùng. 
- Chart.js được phục vụ từ static cùng origin. Excel dùng openpyxl và trả tệp tải xuống trực tiếp. Văn bản do người dùng nhập được xuất dưới kiểu chuỗi, kể cả khi bắt đầu bằng dấu công thức. Báo cáo không kèm dữ liệu sinh trắc học.

### Trình tự demo ở Task 11

1. Chuẩn bị database qua migration cục bộ, secret và tài khoản thử. Sau khi có `cloudflared`, mở Quick Tunnel tới `http://127.0.0.1:8080` để nhận URL. Origin có thể chưa phản hồi trong lúc Waitress chưa chạy.
2. Đặt `FACETRACK_TUNNEL_HOST` thành hostname vừa nhận, không gồm scheme hoặc path. Chạy `python -m facetrack.serve` bằng interpreter web. Mở URL HTTPS công khai trên hai máy ở hai mạng khác nhau và thực hiện các bài nghiệm thu.
3. Khi dừng Cloudflare Quick Tunnel, URL mất hiệu lực. Lần mở tiếp theo có thể cấp hostname mới. Cập nhật cấu hình, khởi động lại Waitress và đăng nhập lại vì cookie gắn với hostname. Dừng cả hai tiến trình sau demo. [Cloudflare Quick Tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/)
## Attendance Kiosk

- Hồ sơ `Employee` có thể không liên kết `User`. Hai portal vẫn dùng phiên cá nhân. Admin tạo hồ sơ không có Portal trên trang Kiosk hoặc tạo hồ sơ có tài khoản trong Quản lý nhân viên.
- `GET /kiosk` phục vụ màn hình kích hoạt hoặc camera. Admin cấp mã có hiệu lực 10 phút. `POST /kiosk/activate` đổi mã một lần lấy cookie thiết bị HttpOnly, SameSite=Strict và Secure trong chế độ Tunnel. SQLite chỉ lưu digest trong `kiosk_devices`. Quyền được đối chiếu mỗi lần chấm công và có thể thu hồi ngay.
- `POST /api/kiosk/check-in` và `POST /api/kiosk/check-out` nhận đúng một ảnh, CSRF và `Idempotency-Key` dạng UUID. Danh tính đến từ nhận diện 1:N trên mẫu đã đồng ý và còn đủ điều kiện. Mô hình tạo embedding một lần, rồi so cosine với gallery. Nếu không có đúng một ứng viên đạt ngưỡng hiện tại, backend từ chối.
- Suy luận chạy ngoài giao dịch. Trong giao dịch SQLite, kiểm tra lại thiết bị và phiên bản gallery trước khi dùng cùng quy tắc chấm công và bảng biên nhận của Portal. Giới hạn chấm công là 20 request mỗi thiết bị và 60 mỗi IP trong một phút.
## Task 13 · Kiến trúc điểm danh sinh viên mặc định

- Blueprint `classroom` phục vụ quản lý, danh sách, báo cáo và màn hình dùng chung. `students` độc lập với `users`, lưu mẫu được cấp phép cùng phiên bản pipeline. Các request dùng ảnh trong bộ nhớ. Gallery chỉ gồm sinh viên đang hoạt động có mẫu tương thích và nằm trong danh sách của buổi.
- `classroom_days` lưu giờ bắt đầu và kết thúc của từng ngày khi mở. `classroom_marks` giữ danh sách, tên, MSSV, lớp và điểm danh theo khóa chính `(day, student_id)`. Một ngày mở tối đa một buổi chung. Quản lý có thể bổ sung hồ sơ đang hoạt động trước khi kết thúc buổi. Giờ mặc định 07:30–17:00, cấu hình mới áp dụng cho buổi chưa mở.
- `active_sessions.classroom_day` khóa phiên quản lý ở phía server. Khi khóa, chỉ màn hình điểm danh, API trạng thái/ghi điểm danh và thao tác xác thực mở khóa được phép. Xác thực lại mật khẩu có giới hạn thử. Sau suy luận, giao dịch kiểm tra lại phiên, thời điểm và gallery trước khi lưu.
- Chế độ cũ có thể bật lại có chủ đích bằng biến `FACETRACK_LEGACY_EMPLOYEE_MODE=1`. Chế độ mặc định không nhận đăng nhập Employee và không mở Kiosk ghép nối. SQLite cũ, checkpoint, Waitress và Trusted Hosts được giữ nguyên.
## Task 14 · Multi-Tenant

- `organizations` định danh đơn vị. `users` bổ sung tên hiển thị, đơn vị, mốc đăng nhập gần nhất và cờ `is_super_admin`. Cơ sở dữ liệu giữ vai trò tương thích `admin` cho cả hai cấp và dùng chỉ mục duy nhất có điều kiện cho chủ hệ thống.
- `active_sessions.organization_id` giữ đơn vị hiện hành trên server. Admin cấp dưới dùng đơn vị cố định trong hồ sơ. Super Admin chọn đơn vị qua POST có CSRF. Máy điểm danh khóa phiên như Task 13 và chặn đổi đơn vị cho đến khi xác thực lại.
- `students`, `classroom_settings`, `classroom_days` và `classroom_marks` có `organization_id`. Hai khóa ngoại ghép của bản ghi điểm danh đi tới buổi và sinh viên trong cùng đơn vị. Khóa duy nhất MSSV là `(organization_id, code)`. Khóa ngày của buổi là `(organization_id, day)`.
- Gallery 1:N được truy vấn lại theo đơn vị và ngày. Chỉ mô hình AI được cache trong tiến trình. Embedding được giữ trong SQLite và tải theo từng lượt suy luận. Sau suy luận, server kiểm tra lại phiên, đơn vị và revision gallery trước khi ghi.
- Migration `f54af8010bc1` chuyển dữ liệu lớp học hiện có sang đơn vị mặc định và nâng `local-admin` đang hoạt động thành Super Admin. Dữ liệu chấm công nhân viên cũ được giữ riêng và Admin cấp dưới không có quyền qua các route cũ.
## Task 14.2 · Vòng đời hồ sơ sinh viên

- `students.deleted_at_utc` và `deleted_by_user_id` đánh dấu Thùng rác. Chỉ mục duy nhất theo đơn vị/MSSV áp dụng cho hồ sơ ngoài Thùng rác. Xóa mềm đổi revision của mẫu hiện có để lượt suy luận đang chạy phải kiểm tra lại. Model vẫn là phần duy nhất được cache. Gallery luôn đọc SQLite theo đơn vị, bỏ qua hồ sơ đã xóa.
- `classroom_marks` dùng khóa chính riêng, giữ khóa duy nhất theo đơn vị/ngày/sinh viên cho lịch sử còn liên kết. Xóa vĩnh viễn đặt `student_id`, `code`, `name` thành NULL và xóa hồ sơ sinh viên cùng embedding trong một transaction. Khóa ngoại của buổi và số liệu báo cáo vẫn được giữ. Nhật ký chỉ lưu ID tài khoản, ID hồ sơ và loại thao tác.
- Lớp, ngày, giờ và các bản Excel từng xuất có thể giúp nhận diện gián tiếp. Mức gỡ định danh trong SQLite không thay thế chính sách lưu trữ và hủy bản sao.


## Task 3 · Điểm danh tự động theo lớp

Khi mở trạm, quản lý chọn một lớp có sinh viên trong roster của tổ chức và ngày đó. Server ký phạm vi đã chọn trong cookie phiên và đối chiếu với tổ chức/ngày hiện hành trong DB. Auto và fallback thủ công cùng lọc theo lớp của roster và hồ sơ hiện tại. Quyền quản trị lớp vẫn nằm trong phạm vi tổ chức. Chế độ toàn đơn vị chỉ dùng quét thủ công.

`POST /classroom/station/auto-mark` nhận một ảnh JPEG/PNG, UUID của vòng quét và số thứ tự. Backend dùng detector/landmarks và cùng mô hình đối sánh, giữ ngưỡng cosine 0,60. Theo mặc định, ba frame tuần tự khác nhau phải khớp cùng sinh viên và revision. Đổi danh tính, lỗi nhận diện, gián đoạn hoặc đổi vòng quét sẽ làm mất chuỗi xác nhận. `202` trả tiến độ, `201` xác nhận ghi mới, `200 ALREADY_CHECKED_IN` trả mốc cũ. `GET /classroom/station/status` trả thời gian còn lại để trình duyệt dừng camera.

Chỉ giữ trạng thái ngắn hạn trong một tiến trình Waitress. Không giữ ảnh/video hoặc embedding mới cho luồng điểm danh. Giao dịch SQLite và khóa duy nhất theo tổ chức, ngày và sinh viên vẫn quyết định lượt ghi đầu giữa nhiều trạm. Backend kiểm tra lại phiên, ngày, hạn buổi và gallery sau suy luận.
