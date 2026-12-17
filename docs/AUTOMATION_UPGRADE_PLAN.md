# Kế hoạch nâng cấp đăng ký và điểm danh tự động

Task 1 · FaceTrack AI · Baseline `0bd1914` trên nhánh `feature/automatic-face-attendance`.

## Kiến trúc và phạm vi

Trình duyệt lấy khung hình webcam, Flask xác thực và kiểm tra dữ liệu, adapter AI chạy MTCNN và InceptionResnetV1, service ghi SQLite. Giữ giao diện Dark Mode, Bootstrap/Jinja, URL tương đối và kiểm soát quyền ở server. Tính năng mới áp dụng cho sinh viên ở Blueprint `classroom`. Luồng nhân viên, desktop, script cài đặt và cấu hình tunnel tiếp tục theo hợp đồng hiện có.

## Hành vi hiện tại

| Luồng | HTTP và xử lý |
| --- | --- |
| Hồ sơ và mẫu sinh viên | Admin tạo/sửa tại `GET/POST /classroom/students/new` hoặc `/classroom/students/<id>/edit`. Trang `GET /classroom/students/<id>/face` dùng `classroom_enroll.html` và `face-camera.js`. Sau khi mở camera, người dùng chụp thủ công 3 ảnh JPEG giữ trong bộ nhớ trình duyệt và bấm lưu. `POST /classroom/faces/<id>` nhận multipart `images` và `kiosk_consent=yes`, kiểm tra đúng 3 ảnh, chạy AI rồi kiểm tra lại phiên, tổ chức, trạng thái và revision trước khi ghi. `DELETE` cùng URL thu hồi mẫu. |
| Điểm danh sinh viên | `GET/POST /classroom/attendance` mở buổi theo tổ chức/ngày, tạo roster từ sinh viên đang hoạt động và khóa phiên quản lý vào station. `GET /classroom/station` render camera. `GET /classroom/station/status` đồng bộ trạng thái và danh sách đã điểm danh, hiện polling khoảng 10 giây. `kiosk.js` yêu cầu mở camera rồi bấm nút để gửi một `image` tới `POST /classroom/station/mark`. `POST /classroom/station/unlock` yêu cầu mật khẩu quản lý. |
| Nhân viên | `POST /api/attendance/verify-face`, `GET /api/attendance/today`, `POST /api/attendance/check-in` và `/check-out`. Điểm danh xác minh 1:1 và dùng UUID `Idempotency-Key` với biên nhận gắn hành động và phiên. Quản trị mẫu dùng `POST/DELETE /api/admin/employees/<id>/face-profile`. |
| Kiosk nhân viên cũ | `GET /kiosk`, `POST /kiosk/activate`, `GET /api/kiosk/status`, `POST /api/kiosk/check-in` và `/check-out`. Thiết bị ghép qua mã, dùng token đã băm để xác thực và so khớp 1:N trong gallery nhân viên có đồng ý. Ghi công qua service nhân viên với khóa idempotency. Chế độ này nằm sau cấu hình legacy. |

### AI và lưu trữ

- Flask giới hạn thân yêu cầu 7 MiB. Bộ giải mã chỉ nhận JPEG/PNG tĩnh, tối đa 2 MiB và 2 triệu pixel mỗi ảnh, từ chối EXIF. Pillow giải mã RGB và adapter đưa BGR qua biên tương thích desktop.
- MTCNN phát hiện tất cả mặt, `min_face_size=40`. Web đòi đúng một mặt, confidence **lớn hơn 0,90** và cạnh nhỏ nhất của crop sau khi cắt theo biên ảnh **ít nhất 40 px**. Hiện chưa có chặn ảnh mờ, góc mặt, ảnh trùng, đổi người trong loạt ảnh hoặc liveness.
- InceptionResnetV1 dùng checkpoint VGGFace2 xác minh SHA-256 trên CPU ở web. Crop được đưa về RGB, resize 160×160 và chuẩn hóa theo facenet-pytorch. Mỗi vector 512 chiều hữu hạn được chuẩn hóa L2. Mẫu là trung bình các vector đã chuẩn hóa rồi chuẩn hóa lại. Cosine **từ 0,60 trở lên** được tính là khớp. Nhận diện 1:N chỉ chấp nhận đúng một mẫu qua ngưỡng, từ chối khi không có hoặc nhiều mẫu đạt ngưỡng.
- Web lưu vector trung bình little-endian float32 2.048 byte trong `Student.face_reference` cùng model, pipeline `mtcnn-bgr-v1`, revision và dấu thời gian đồng ý. Nhân viên dùng `FaceProfile`. Ảnh upload sinh viên được xử lý trong bộ nhớ. không có kho ảnh web riêng. Desktop collector ghi ảnh vào `data/faces/`. CLI nhập mẫu desktop là luồng riêng của nhân viên. Không chép các ảnh này vào web.
- Hồ sơ có MSSV, họ tên, lớp, trạng thái và tổ chức. Xóa mềm ẩn sinh viên khỏi gallery và giữ mẫu để khôi phục. xóa vĩnh viễn gỡ hồ sơ/mẫu và tách định danh khỏi lịch sử theo luồng hiện hành.

### Quyền, đồng thời và chống trùng

- Tổ chức lấy từ phiên DB và tài khoản, Super Admin dùng tổ chức đã chọn. Nhân viên không vào station sinh viên. Truy vấn hồ sơ, roster, lịch sử và xuất Excel đều theo tổ chức. `class_name` hiện là nhãn/lọc, **chưa phải phạm vi quyền độc lập**. Gallery xác định theo tổ chức + ngày, sinh viên hoạt động, chưa xóa, có đồng ý, đúng model/pipeline và có revision. Không thêm bộ lọc lớp do client chỉ định vào thao tác ghi.
- Station kiểm tra ngày theo `Asia/Ho_Chi_Minh` và hạn buổi ở server, chụp snapshot gallery, nhả giao dịch khi suy luận, rồi khóa và kiểm tra lại phiên, tổ chức, ngày, roster/revision và tuổi kết quả tối đa 30 giây. Ghi UTC. Khóa duy nhất `(organization_id, day, student_id)` và kiểm tra `marked_at` trong giao dịch bảo toàn lần ghi đầu. Phản hồi 201 cho lần đầu, 200 cùng mốc cũ nếu đã ghi. Endpoint này hiện dùng điều kiện ghi theo bản ghi ngày và không có biên nhận UUID riêng như luồng nhân viên.
- SQLite WAL, `BEGIN IMMEDIATE` và busy timeout hỗ trợ nhiều kết nối nhưng chỉ một lượt ghi cùng lúc. Waitress có 6 thread, giới hạn 64 kết nối. Suy luận chỉ một lượt mỗi tiến trình, khóa không chờ trả `AI_BUSY` 503. Gallery được đọc lại sau AI để phát hiện thay đổi. Giới hạn station hiện tại là 30 lượt/phút/quản lý và 60 lượt/phút/IP. luồng mẫu dùng mặc định 10 lượt/phút/tài khoản và 40 lượt/phút/IP. Polling chỉ đồng bộ giao diện.

### HTTPS và bộ khởi động

`START.bat` gọi `scripts/startup.ps1` và `start_server.ps1 -Mode Ngrok`. Waitress chỉ nghe 127.0.0.1:8080 và ngrok dùng hostname chính xác trong cấu hình. `START_LOCAL.bat` dùng 8081. `STOP.bat` kiểm tra thông tin nhận dạng tiến trình. `INSTALL.bat` quản lý venv, SQLite và Super Admin cho cài mới. Không cần sửa các script ở Task 2 nếu hợp đồng triển khai không đổi.

Trình duyệt cần HTTPS hoặc localhost để dùng camera. Giữ cookie Secure qua tunnel, CSRF cùng origin, forwarded headers từ loopback và `--inspect=false`. TLS kết thúc tại ngrok, nên Full Capture phải tắt riêng. Không gửi video liên tục, không ghi body ảnh vào log và xử lý độ trễ, lỗi mạng, timeout, 413, 429 và 503. Khả năng tải qua tunnel phụ thuộc đường truyền và cấu hình tài khoản. cần đo ở môi trường thử với ảnh tổng hợp.

## Thiết kế đề xuất

### Thu 20 ảnh hợp lệ

1. Admin chọn đúng hồ sơ và xác nhận đồng ý trước khi bật thu tự động. Hiển thị 0–20 theo số server đã chấp nhận. vẫn có nút dừng/hủy và xác nhận thay mẫu đã có.
2. Thêm API sinh viên để tạo phiên, nộp từng khung và hủy. Gắn phiên với tổ chức, sinh viên, tài khoản/phiên đăng nhập và revision ban đầu. Giới hạn thời hạn và số phiên. chỉ một request xử lý khung đang chờ trên mỗi trình duyệt. Mỗi khung có số thứ tự để gửi lại an toàn khi timeout.
3. Dùng kiểm tra ảnh/crop hiện tại. Đánh giá thêm độ mờ, ảnh gần trùng và độ nhất quán danh tính giữa các khung trước khi chọn ngưỡng bằng fixture tổng hợp. Khung lỗi không tăng bộ đếm. Chỉ lưu tạm embedding và dữ liệu tối thiểu để phát hiện gửi lại trong SQLite, không lưu JPEG. Nếu cần migration, chỉ thêm bảng phiên/mẫu tạm với giới hạn kích thước, TTL và xóa khi hủy, hết hạn hoặc hoàn tất. Xác minh lại phiên, quyền, consent và revision sau AI trước mỗi lần ghi. không giữ khóa SQLite khi suy luận.
4. Khung hợp lệ thứ 20 kích hoạt ghi mẫu trung bình và audit trong một giao dịch. Yêu cầu lặp không lưu hai lần. Hủy hoặc lỗi giữ mẫu cũ. Giữ bộ đọc embedding cũ và API ba ảnh riêng trong giai đoạn chuyển đổi. Nếu cách tạo tham chiếu thay đổi, phân biệt phiên bản hồ sơ mới và cho phép gallery đọc cả hai sau kiểm thử đối sánh. Không đổi tiền xử lý/weights trong Task 2.

### Điểm danh tự động

- Sau khi admin mở station và cấp quyền camera, lập lịch gửi từng JPEG đến API station hiện có. Chỉ một yêu cầu đang xử lý. bắt đầu với khoảng cách 3 giây để thấp hơn quota theo tài khoản, hiệu chỉnh theo đo đạc và tình huống nhiều tab chung IP. Tôn trọng `Retry-After`, lùi nhịp khi 503 hoặc lỗi mạng, tạm ngừng khi tab ẩn/camera mất. Dừng khi buổi đóng, phiên bị thay, người dùng dừng hoặc rời trang.
- Cooldown sau khi ghi thành công hoặc nhận phản hồi đã ghi nhằm giảm tải. Nếu dùng khung không có mặt để bật lại vòng quét, giới hạn nhịp để người tiếp theo không bị bỏ qua. Việc ghi và chống trùng vẫn do server quyết định. hủy fetch không đảm bảo server chưa ghi. Polling phải đối chiếu mốc giờ sau timeout.
- Giữ cơ chế từ chối ambiguous và ngưỡng hiện có cho tới khi có kết quả đo. Tự động hóa không giải quyết ảnh phát lại. giữ station dưới giám sát và xác nhận tiêu chí chống giả mạo trước triển khai rộng.

## File dự kiến

| File | Phạm vi dự kiến |
| --- | --- |
| `facetrack/static/js/face-camera.js`, `facetrack/templates/classroom_enroll.html` | Thu tự động và phản hồi từng khung, tách khỏi luồng nhân viên. |
| `facetrack/static/js/kiosk.js`, `facetrack/templates/classroom_station.html` | Lịch quét, dừng, cooldown, phản hồi trạng thái chỉ trong classroom. |
| `facetrack/blueprints/classroom.py`, `facetrack/services/classroom.py`, `facetrack/ai/recognition.py` | API phiên đăng ký, giao dịch, kiểm tra khung và tái sử dụng nhận diện. |
| `facetrack/__init__.py`, `models.py` trong `facetrack/`, `migrations/` | Khi cần khai báo xử lý multipart trong bộ nhớ và schema staging tương thích ngược. |
| `tests/`, `REQUIREMENTS.md`, `ARCHITECTURE.md`, `docs/TEST_PLAN.md` và tài liệu triển khai liên quan | Kiểm thử hồi quy, hợp đồng API và tiêu chí nghiệm thu. |

## Kế hoạch kiểm thử và phục hồi

| Rủi ro | Kiểm thử nghiệm thu |
| --- | --- |
| Thu thiếu hoặc sai người | Fixture 19/20/21 ảnh, ảnh trùng, 0 hoặc nhiều mặt, ảnh lỗi/EXIF/oversize, crop nhỏ, confidence biên, vector bất thường và đổi người giữa chừng. Không đổi mẫu cũ cho tới khi đủ 20 ảnh hợp lệ. |
| Ghi đè hoặc vượt quyền | Đổi phiên/tổ chức và thu hồi mẫu trong lúc AI chạy, hủy/hết hạn, hai tab gửi cùng số thứ tự và mở phiên khác. Xác nhận cleanup staging, audit và CSRF. không truy cập chéo tổ chức qua ID, lịch sử hay Excel. |
| Điểm danh trùng hoặc sai ngày | Hai kết nối SQLite độc lập quét cùng sinh viên, timeout sau commit, ảnh không khớp/ambiguous, roster đổi, buổi đóng trong lúc AI, sát nửa đêm giờ Việt Nam. Một mốc giờ gốc được giữ. |
| Quá tải và lỗi trình duyệt | Chạy nhiều tab và đo p50/p95, tỷ lệ 429/503, độ trễ người kế tiếp. Verify một request đang chờ, dừng camera khi rời trang, cấp/từ chối/mất quyền camera, mất mạng và phục hồi. Chạy local rồi HTTPS thử nghiệm với ảnh tổng hợp. |
| Migration và tương thích | SQLite mới và SQLite fixture nâng cấp, mẫu 3 ảnh và mẫu 20 ảnh đối sánh hồi quy, xác minh web/desktop legacy, Dark Mode và điều hướng bàn phím. Chạy lại bộ test hiện hành trước khi bật mặc định. |

Sao lưu trước migration và xác minh trên bản riêng. Có thể tắt vòng tự động bằng cấu hình rollout và trở về luồng thủ công trong khi giữ bản ghi mới. Nếu thực sự phải phục hồi SQLite, diễn tập trước trên bản cô lập, kiểm tra yêu cầu xóa/thu hồi phát sinh sau thời điểm backup và đối chiếu các bản ghi mới trước khi mở lại. Không dùng bản backup thật cho CI.

## Kết quả Task 1

- Working tree sạch khi bắt đầu. Baseline Python web qua `pip check`. `unittest discover -s tests` chạy **85 bài, tất cả đạt**, khoảng 80 giây. Dùng khóa giả, bỏ nạp dotenv và ép SQLite thử nghiệm. Không dùng dữ liệu khuôn mặt thật cho test.
- SQLite Online Backup API tạo snapshot nhất quán từ kết nối chỉ đọc. `integrity_check` và `foreign_key_check` đạt. Đối chiếu SHA-256 200 tệp desktop trước/sau sao lưu và với bản sao. Hai nguồn có thời điểm snapshot độc lập, không có giao dịch chung.
- Bản sao được giữ ngoài Git trong thư mục riêng với quyền Windows giới hạn cho tài khoản thực thi và SYSTEM. Chưa diễn tập khôi phục vào một ứng dụng độc lập hoặc xác minh mã hóa ổ đĩa.
- Chưa đo throughput AI thật, webcam hoặc HTTPS qua ngrok. Các mục này là tiêu chí cho giai đoạn triển khai tiếp theo.


## Triển khai Task 2

Trang tạo sinh viên dùng `POST /classroom/faces/automatic/<uuid>` để bắt đầu, `POST .../frame` để nộp một ảnh kèm số thứ tự và `DELETE .../frame` để hủy. Các yêu cầu giữ CSRF và quyền admin trong tổ chức hiện hành. Phản hồi `accepted` do server quyết định, và `saved=true` chỉ được trả sau commit. Gửi lại cùng số thứ tự trong phiên trả về tiến độ hiện có. Đã lưu thì thao tác hủy trả về trạng thái lưu và không xóa sinh viên.

Phiên thu mẫu ở bộ nhớ tiến trình Waitress hiện hành, tối đa 32 phiên và tồn tại tối đa 180 giây. Dữ liệu tạm được xóa khi hủy, hết hạn hoặc ghi thành công. Khởi động lại tiến trình sẽ mất phiên chưa hoàn tất. Thiết kế này dành cho một tiến trình Waitress và không dùng thêm bảng SQLite. Khi triển khai nhiều tiến trình, cần cơ chế chia sẻ phiên thu mẫu trước khi bật chức năng. Nếu mất phản hồi và hết thời gian giữ phiên, kiểm tra MSSV trong danh sách trước khi đăng ký lại.

Mặc định chờ ít nhất 800 ms sau mỗi lượt gửi. Có thể đặt `AUTO_ENROLL_INTERVAL_MS` trong khoảng 500–1000. MTCNN cung cấp landmarks. Vùng hướng dẫn, độ sáng, độ nét, độ giống giữa khung và sự hiện diện của landmarks được đánh giá bằng ngưỡng kinh nghiệm. Kiểm tra vật che dựa trên confidence và landmarks. Chưa có bộ đánh giá che khuất hoặc liveness chuyên biệt. Giữ cấu trúc embedding 512 chiều và tiền xử lý hiện tại. Schema, ghi điểm danh và luồng cập nhật mẫu cũ không đổi.


## Triển khai Task 3

Chọn lớp khi mở trạm, bật camera một lần rồi dùng quét tự động. Quản lý có thể tắt tự động để hiện thao tác quét thủ công. Hệ thống khóa phạm vi theo tổ chức, ngày và lớp đã chọn trên server. Giờ mở trạm và giờ đóng áp dụng quy tắc hiện có. Giờ bắt đầu theo cấu hình tiếp tục là mốc tính đi muộn.

Cấu hình trong môi trường web:

| Biến | Mặc định | Khoảng |
| --- | ---: | ---: |
| `STATION_PREVIEW_FPS` | 30 | 1–30 |
| `STATION_INTERVAL_MS` | 400 | 334–5000 |
| `STATION_FRAME_WIDTH` | 640 | 320–1280 |
| `STATION_FRAME_HEIGHT` | 480 | 240–960 |
| `STATION_CONFIRM_FRAMES` | 3 | 3–8 |
| `STATION_COOLDOWN_MS` | 3000 | 1000–10000 |

Khung gửi giữ tỷ lệ nguồn camera và nằm trong giới hạn kích thước cấu hình. Nhịp thực tế phụ thuộc thời gian xử lý, đường truyền và phản hồi bận. Khi mất kết nối, client kiểm tra trạng thái đã ghi và tạo vòng xác nhận mới. Tiến độ xác nhận lưu trong RAM từng tiến trình, tự đặt lại khi đổi vòng quét, mất chuỗi hoặc hết hạn. Để giữ một chuỗi qua nhiều worker cần kho chia sẻ hoặc định tuyến nhất quán.

Ảnh hoặc video phát lại có thể vượt qua kiểm tra chất lượng và ba khung; không dùng làm bằng chứng liveness. Ứng dụng không gửi ảnh tới dịch vụ AI ngoài. Ngrok vẫn chuyển tiếp lưu lượng cùng origin và kết thúc TLS tại hạ tầng của họ. Dùng Local khi dữ liệu không được phép đi qua trung gian. Khi demo qua ngrok, giữ Full Capture tắt và không gửi dữ liệu thật khi chưa có đồng ý và phê duyệt phù hợp.


## Task 3.1 · Thu mẫu nhanh và giữ mốc điểm danh đầu

Hai chuỗi hướng dẫn trong template đăng ký bị ghi thành dấu hỏi từ bước ghi file. Template và HTTP đã dùng UTF-8. Khôi phục hai chuỗi trực tiếp và kiểm tra nội dung qua HTTP cùng thông báo JavaScript và JSON.

Sau khi backend xác thực khung đầu, trình duyệt thu khung mới khoảng mỗi 250 ms. Một request gửi tối đa bốn ảnh đến endpoint `/classroom/faces/automatic/<uuid>/frame` bằng các phần `images`, `sequence` và `batch_id`. Server xác thực từng ảnh, chạy embedding theo lô, trả chỉ số ảnh đã chấp nhận cùng số lượng mẫu hợp lệ. ID nhóm cho phép gửi lại nhóm cuối trong hạn phiên khi mất phản hồi. API một ảnh vẫn được hỗ trợ. Trình duyệt chỉ có một request xử lý đang mở, giới hạn tổng số ảnh đang chờ và đã hợp lệ là 20, và không chụp lại cùng thời điểm video. Khung lỗi được thay bằng khung mới.

Mặc định `AUTO_ENROLL_INTERVAL_MS=250`. Thu ảnh và kiểm tra AI có thể chồng thời gian. Trong DevTools, dùng Performance entries `facetrack.enrollment.camera`, `facetrack.enrollment.capture` và `facetrack.enrollment.total`. Trình duyệt đo từ lúc bấm đến khi sẵn sàng camera, từ timestamp ảnh hợp lệ đầu tới ảnh hợp lệ cuối, và từ lúc bấm đến phản hồi lưu. Các phản hồi nhóm trả `model_ms`, `validation_ms`, `embedding_ms` và `save_ms` để đối chiếu chi phí phía server. Mục tiêu khoảng 5 giây áp dụng cho thời gian thu khi chất lượng ảnh và tốc độ xử lý đáp ứng, không bao gồm thời gian cấp quyền camera. Môi trường thử nghiệm hiện dùng PyTorch CPU.

Cả quét tự động và thủ công dùng ghi có điều kiện `marked_at IS NULL` trong giao dịch hiện có. Đọc lại timestamp đã lưu để trả phản hồi. Báo cáo dùng timestamp đầu và giờ quy định lưu theo ngày, nên nhận diện lại không đổi trạng thái. Phạm vi duy nhất là sinh viên, tổ chức và ngày theo giờ Việt Nam. Chọn lớp giới hạn đối sánh nhưng không tạo buổi thứ hai cùng ngày. Chưa có nhiều ca độc lập trong một ngày, và lần này không thay schema/hồi tố dữ liệu.


## Task 3.2 · Tiến độ đăng ký và kiểm tra khung trùng

Ngưỡng chênh lệch trung bình trên ảnh xám 24×24 của bản trước loại cả ảnh mới khi sinh viên nhìn thẳng và thay đổi ít giữa các lần chụp. Từ Task 3.2, chỉ loại khung có pixel giải mã và kích thước trùng tuyệt đối. Dấu vân tay SHA-256 tạm ở bộ nhớ phiên dùng để chặn ảnh đó trước khi chạy lại AI. Confidence, độ sáng, độ nét, vùng nhận diện, kiểm tra landmarks và ngưỡng nhất quán danh tính giữ nguyên. Quy tắc này không phải kiểm tra liveness.

API trả `accepted_count` làm nguồn duy nhất cho thanh tiến độ. Trường `accepted` vẫn còn để tương thích với client cũ. `processed_count` và `rejected_counts` phục vụ chẩn đoán mà không ghi ảnh hay embedding ra log. Giao diện hiển thị tiến độ đã xác nhận và hướng dẫn tương ứng với lý do từ chối gần nhất.

Chỉ có một timer thu khoảng 250 ms, tối đa bốn ảnh chờ và bốn ảnh trong request đang xử lý. Sau ảnh đầu đạt, trình duyệt có thể thu song song với xử lý nhóm; trước đó chỉ gửi từng ảnh để đưa hướng dẫn sớm. Khi tốc độ xử lý không theo kịp, bộ thu dừng ở giới hạn hàng đợi. Phiên thử tối đa 60 ảnh và dừng nếu không có tiến triển trong khoảng 25 giây. Backend giới hạn 20 ảnh hợp lệ và lưu cùng giao dịch hiện có.
