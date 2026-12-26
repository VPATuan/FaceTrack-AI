# FaceTrack AI

**Đồ án DA1 · Đại học Bách khoa Hà Nội**  
**Sinh viên** Vũ Phú Anh Tuấn — 20233703

FaceTrack AI hỗ trợ điểm danh sinh viên bằng webcam. Người quản lý đăng ký mẫu có sự đồng ý của sinh viên, mở phiên điểm danh trên trình duyệt và đối chiếu kết quả trong lịch sử của đơn vị.

## Chức năng

- Super Admin tạo đơn vị, cấp tài khoản quản lý và chọn đơn vị làm việc.
- Admin quản lý hồ sơ sinh viên, đăng ký khuôn mặt tự động từ 20 ảnh hợp lệ, đưa hồ sơ vào thùng rác và khôi phục.
- Máy điểm danh dùng chung nhận ảnh từ camera trình duyệt. Máy chủ xác định thời gian và ghi nhận kết quả.
- Trang báo cáo hiển thị biểu đồ, cho phép tra cứu lịch sử và xuất Excel.
- Mã chấm công nhân viên được giữ ở chế độ tương thích. Ứng dụng desktop có điểm vào riêng tại `main.py`.

## Docker Local

Trên máy Windows đã có Docker Desktop chạy Linux containers, mở `START_DOCKER.bat` để build và truy cập `http://127.0.0.1:8082`. Khi chạy lần đầu, dùng lệnh tạo Super Admin hiện trong cửa sổ launcher. Dùng `STOP_DOCKER.bat` để dừng FaceTrack Docker và giữ dữ liệu.

[Hướng dẫn Docker](docs/DOCKER_DEPLOYMENT_GUIDE.md) · [Báo cáo kiểm thử Docker](docs/DOCKER_TEST_REPORT.md)

### Cài đặt và vận hành

1. Cài Docker Desktop, chọn Linux containers và chuẩn bị checkpoint VGGFace2 đã xác minh như phần bên dưới. Launcher nhập checkpoint vào volume model.
2. Mở `START_DOCKER.bat`. Thực hiện lệnh tạo Super Admin mà launcher hiển thị khi DB mới chưa có tài khoản quản trị. Mở trang đăng nhập trên cổng loopback 8082 và cấp quyền camera khi sử dụng.
3. Dùng `STOP_DOCKER.bat` để dừng. DB và checkpoint nằm trên hai named volume. Tạo snapshot SQLite và kiểm tra restore sang project riêng theo [hướng dẫn backup và restore](docs/DOCKER_DEPLOYMENT_GUIDE.md#lưu-trữ-và-sao-lưu).

## Railway Cloud

Bản demo đã triển khai tại [FaceTrack AI trên Railway](https://facetrack-ai-production.up.railway.app). Bản demo dùng SQLite tạm thời và Railway Trial với credit một lần 5 USD trong tối đa 30 ngày. Dùng dữ liệu tổng hợp cho các lượt thử.

1. Khi có phê duyệt triển khai, liên kết service Railway với repo và nhánh đã duyệt, root repo và Dockerfile Linux amd64. Giữ một replica. Đặt **Start Command** thành `python -m facetrack.cloud_demo`.
2. Tạo domain HTTPS và đặt `FACETRACK_CLOUD_HOST` đúng hostname Railway, bỏ scheme và đường dẫn. Cấu hình `SECRET_KEY` ngẫu nhiên độc lập, tối thiểu 32 ký tự, trong Railway Variables. Waitress đọc `PORT`; đặt Deploy Healthcheck là `/healthz`. Ứng dụng tự migrate DB tạm, tải và xác minh checkpoint rồi nạp AI.
3. Khi được cấp quyền console trong service đang chạy, tạo Super Admin qua prompt ẩn bằng `python -m flask --app facetrack.cloud_demo:create_demo_app create-admin --owner`. Truy cập bằng HTTPS, kiểm tra `/healthz`, `/readyz/ai`, sau đó đăng nhập và mở trang đăng ký hoặc điểm danh.
4. Theo dõi credit trong Dashboard. Sau khi Railway thay container hoặc redeploy, chuẩn bị khả năng phải tạo lại tài khoản demo và hồ sơ tổng hợp.

[Cấu hình Cloud và điều kiện triển khai](docs/CLOUD_DEPLOYMENT_GUIDE.md) · [So sánh bốn phương thức](docs/DEPLOYMENT_COMPARISON.md)

## Kiến trúc

```mermaid
flowchart LR
    Browser[Trình duyệt và webcam] --> W[Waitress]
    W --> F[Flask và Blueprints]
    F --> S[Services]
    S -->|Đối sánh| A[Adapter AI trên CPU]
    A --> M[MTCNN và InceptionResnetV1]
    S -->|SQLAlchemy| DB[(SQLite)]
    F -->|Jinja và JSON| Browser
```

Giao diện dùng Bootstrap 5, JavaScript và Chart.js. Flask-Login quản lý đăng nhập, Flask-WTF bảo vệ CSRF và Werkzeug băm mật khẩu. Flask-Migrate quản lý schema. Máy chủ lưu mốc thời gian UTC và tính ngày theo `Asia/Ho_Chi_Minh`. Báo cáo Excel dùng openpyxl.

### Nhận diện khuôn mặt

1. Pillow giải mã ảnh. NumPy chuyển RGB sang BGR theo hợp đồng `mtcnn-bgr-v1`.
2. MTCNN phát hiện khuôn mặt. Adapter dùng bộ xử lý ảnh của DA1 và InceptionResnetV1 với trọng số VGGFace2 qua PyTorch CPU.
3. Mỗi mẫu cho vector 512 chiều. Hệ thống lấy trung bình các vector hợp lệ rồi chuẩn hóa để lưu mẫu. Luồng tự động cho sinh viên mới yêu cầu 20 ảnh. Mẫu cũ và luồng cập nhật mẫu hiện có vẫn được hỗ trợ.
4. Khi điểm danh, hệ thống so sánh độ tương đồng cosine với ngưỡng 0,60. Service kiểm tra phiên và quyền trước khi ghi dữ liệu.

### Thư mục chính

| Đường dẫn | Vai trò |
| --- | --- |
| `wsgi.py`, `facetrack/` | App factory, cấu hình, model và CLI |
| `facetrack/blueprints/`, `facetrack/services/` | HTTP, phân quyền, nghiệp vụ và giao dịch |
| `facetrack/ai/`, `detector/`, `recognizer/` | Adapter web và mã AI dùng chung |
| `facetrack/templates/`, `facetrack/static/` | Jinja, CSS, JavaScript, phông chữ và thư viện giao diện |
| `migrations/`, `scripts/` | Lịch sử schema và script PowerShell |
| `tests/`, `docs/` | Kiểm thử và tài liệu kỹ thuật |
| `main.py`, `UI/`, `cam/`, `collector/` | Ứng dụng desktop DA1 |
| `instance/`, `data/`, `backups/` | Dữ liệu riêng trên máy, nằm ngoài Git |

## Cài mới trên Windows

Dùng Git, PowerShell và Python 3.11 x64. Chạy các khối lệnh trong cùng cửa sổ, từ một thư mục clone mới. Kiểm tra môi trường không kế thừa `DATABASE_URL` của hệ thống khác.

```powershell
git clone https://github.com/VPATuan/FaceTrack-AI.git
Set-Location FaceTrack-AI
py -3.11 -m venv .venv-web
$py = ".\.venv-web\Scripts\python.exe"
& $py -m pip install -r requirements.txt -r requirements-ai.txt
& $py -m pip check
```

Hai manifest dành cho web. Desktop cần môi trường riêng với PySide6 và OpenCV có GUI. Xem [hướng dẫn PyCharm](docs/PYCHARM_SETUP.md).

### Khởi động nhanh trên Windows

- **`INSTALL.bat`** dành cho máy mới đã cài Python 3.11 x64 kèm launcher `py`. Script tạo `.venv-web`, cài hai manifest, chạy `pip check`, tạo `.env` nếu thiếu và khởi tạo SQLite mặc định nếu chưa có. Nhập tài khoản Super Admin ở prompt khi database mới được tạo. SQLite hiện có được kiểm tra phiên bản migration. Nếu đã tạo SQLite mà chưa hoàn thành prompt, chạy `flask --app wsgi create-admin --owner` bằng interpreter web theo hướng dẫn bên trên.
- **`START_LOCAL.bat`** chạy Waitress ở `http://127.0.0.1:8081` và mở trình duyệt khi trang đăng nhập trả lời. Đây là chế độ phù hợp để giảng viên chạy thử.
- **`START.bat`** chạy Waitress trên cổng 8080 rồi kết nối ngrok bằng đúng `NGROK_HOST` trên máy demo. Cài và xác thực ngrok v3 trước, tắt Full Capture và cấu hình hostname như phần demo HTTPS. Script chờ trang đăng nhập qua HTTPS trước khi mở trình duyệt.
- **`STOP.bat`** dừng các tiến trình do các launcher trên khởi động trong bản cài này. Nếu cổng hoặc ngrok đã được sử dụng bên ngoài launcher, hãy dùng phiên đang chạy. Launcher không tiếp quản các tiến trình đó.

Tải checkpoint theo hướng dẫn nếu cần thử nhận diện. Khi có lỗi, cửa sổ batch giữ thông báo để bạn đọc. Xem [hướng dẫn triển khai](docs/DEPLOYMENT_GUIDE.md) để kiểm tra cấu hình chi tiết.

### Cấu hình và database mới

Lệnh sau tạo khóa ngẫu nhiên trực tiếp trong `.env`. Chế độ tạo độc quyền bảo vệ file đã có. Giữ kín file này và giữ nguyên khóa giữa các lần chạy.

```powershell
& $py -c "from pathlib import Path; import secrets; t=Path('.env.example').read_text(encoding='utf-8-sig'); Path('.env').open('x',encoding='utf-8').write(t.replace('SECRET_KEY=', 'SECRET_KEY='+secrets.token_hex(32),1))"
& $py -m flask --app wsgi db upgrade
& $py -m flask --app wsgi db check
& $py -m flask --app wsgi create-admin --owner
```

Migration tạo `instance/facetrack.sqlite3` và đơn vị ban đầu. Nhập tên đăng nhập riêng và xác nhận mật khẩu dài 12–128 ký tự tại prompt ẩn. Chỉ tạo Super Admin một lần. Không truyền mật khẩu qua dòng lệnh. Có thể bắt đầu với danh sách sinh viên trống.

### Tải trọng số trước khi nhận diện

Tải [checkpoint VGGFace2 của facenet-pytorch](https://github.com/timesler/facenet-pytorch/releases/tag/v2.2.9) vào thư mục mặc định và kiểm tra SHA-256.

```powershell
$dir = "instance/torch/checkpoints"
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$file = "$dir/20180402-114759-vggface2.pt"
Invoke-WebRequest -Uri "https://github.com/timesler/facenet-pytorch/releases/download/v2.2.9/20180402-114759-vggface2.pt" -OutFile $file
if ((Get-FileHash $file -Algorithm SHA256).Hash -ne "281cebca8662831adb987a874bdcb36e73f5b1c6dc5ee5878f305e985625d99b") { throw "Checkpoint không hợp lệ" }
```

Ứng dụng kiểm tra lại hash khi nạp model. Nếu lưu ở nơi khác, đặt `FACE_CHECKPOINT` trong `.env` bằng đường dẫn tuyệt đối.

### Chạy local

```powershell
& .\scripts\start_server.ps1
```

Mở [Waitress trên máy cá nhân](http://127.0.0.1:8081), đăng nhập và cấp quyền camera khi cần. Vào **Đăng ký sinh viên**, sau đó chọn **Điểm danh**. Dùng dữ liệu tổng hợp cho kiểm thử tự động.

### Demo HTTPS qua ngrok

Trên bản clone mới, cài agent ngrok và cấu hình Authtoken theo hướng dẫn trong Dashboard, bên ngoài repository. Tắt Full Capture. Thay giá trị mẫu `attendance.example.invalid` của `NGROK_HOST` trong `facetrack/tunnel.py` trên máy demo bằng đúng hostname được cấp, không gồm giao thức hoặc đường dẫn. Giữ thay đổi này ở máy cá nhân. Chế độ ngrok hiện đọc hằng số này trực tiếp.

Chạy hai lệnh ở hai terminal riêng, thay tên miền mẫu trong lệnh thứ hai cho khớp.

```powershell
& .\scripts\start_server.ps1 -Mode Ngrok
ngrok http http://127.0.0.1:8080 --url https://attendance.example.invalid --inspect=false
```

Dùng HTTPS cho camera và cookie Secure. Giữ Waitress trên loopback, không mở debug hoặc công khai cổng nội bộ. Xem [hướng dẫn triển khai và Cloudflare Quick Tunnel](docs/DEPLOYMENT_GUIDE.md).

### Đăng ký sinh viên tự động

Trong **Đăng ký sinh viên**, nhập họ tên, MSSV và lớp, xác nhận đồng ý rồi bấm **Bắt đầu đăng ký** và cấp quyền camera. Đặt khuôn mặt trong khung và nhìn thẳng, giữ đủ ánh sáng. Hệ thống thu khoảng 4 ảnh/giây trong điều kiện tốt và hiển thị tiến độ theo số ảnh đã được máy chủ chấp nhận. Hồ sơ được lưu sau 20 ảnh hợp lệ. Bấm **Hoàn tất** để làm trống biểu mẫu cho sinh viên tiếp theo. Có thể hủy trong khi đang thu ảnh.

Khi mở máy **Điểm danh**, chọn lớp rồi cấp quyền camera để trạm tự quét. Hệ thống xác nhận ba khung liên tiếp theo mặc định. Có thể tắt tự động và dùng **Quét thủ công**. Xem [cấu hình trạm và giới hạn](docs/AUTOMATION_UPGRADE_PLAN.md#triển-khai-task-3).

## Kiểm thử

```powershell
& $py -B -m unittest discover -s tests -v
```

Bộ test dùng SQLite thử nghiệm và mô phỏng suy luận. Chạy riêng [kiểm tra webcam](docs/WEBCAM_TEST.md) khi đã có checkpoint hợp lệ. Một số tài liệu mô tả luồng nhân viên ở các giai đoạn trước. Xem thêm [kế hoạch kiểm thử](docs/TEST_PLAN.md) và [kiến trúc](ARCHITECTURE.md).

## Hạn chế và hướng phát triển

- Chưa có kiểm tra người thật. Ảnh hoặc video phát lại có thể đánh lừa hệ thống. Cần đánh giá chống giả mạo và đo tỷ lệ nhận nhầm trong các điều kiện ánh sáng khác nhau.
- SQLite và suy luận CPU phù hợp với demo nhỏ. Cần đo độ trễ và tải ghi đồng thời trước khi mở rộng.
- Cần tách hostname ngrok khỏi mã nguồn và bổ sung kiểm thử triển khai tự động. Không đưa ảnh, embedding, database, bản sao lưu hoặc khóa vào Git.


Xem [báo cáo hồi quy cuối](docs/FINAL_TEST_REPORT.md), [tổng kết dự án](docs/FINAL_PROJECT_SUMMARY.md) và [giới hạn đã biết](docs/KNOWN_LIMITATIONS.md).
