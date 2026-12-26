# Hướng dẫn triển khai

Chạy lệnh từ thư mục gốc dự án. Dùng dữ liệu tổng hợp khi demo công khai. DB và bản sao lưu có thể chứa embedding và dữ liệu cá nhân. Giới hạn quyền đọc, lưu bản sao ở nơi riêng tư và giữ ngoài Git.

## Local

**Điều kiện.** Windows, Python 3.11 x64 và trình duyệt có webcam. Chạy `INSTALL.bat` để tạo `.venv-web`, cài hai manifest, chạy `pip check` và khởi tạo DB mặc định khi chưa có. Với DB hiện có, sao lưu trước khi nâng cấp.

Có thể cài và khởi tạo thủ công bằng PowerShell:

```powershell
py -3.11 -m venv .venv-web
$webPython = ".\.venv-web\Scripts\python.exe"
& $webPython -m pip install -r requirements.txt -r requirements-ai.txt
& $webPython -m pip check
& $webPython -c "from pathlib import Path; import secrets; t=Path('.env.example').read_text(encoding='utf-8-sig'); Path('.env').open('x',encoding='utf-8').write(t.replace('SECRET_KEY=', 'SECRET_KEY='+secrets.token_hex(32),1))"
& $webPython -m flask --app wsgi db upgrade
& $webPython -m flask --app wsgi db check
& $webPython -m flask --app wsgi create-admin --owner
```

Chỉ tạo `.env` và chủ hệ thống khi chưa có. Nhập mật khẩu tại prompt ẩn. Giữ khóa ổn định giữa các lần chạy. Nếu có `DATABASE_URL`, xác nhận nó trỏ đúng SQLite cho bản đang cài.

### Checkpoint AI

Local, Ngrok và Docker Local dùng checkpoint chuẩn bị trên máy. Tải và kiểm tra SHA-256:

```powershell
$modelDir = 'instance/torch/checkpoints'
New-Item -ItemType Directory -Force -Path $modelDir | Out-Null
$modelFile = "$modelDir/20180402-114759-vggface2.pt"
Invoke-WebRequest -Uri 'https://github.com/timesler/facenet-pytorch/releases/download/v2.2.9/20180402-114759-vggface2.pt' -OutFile $modelFile
if ((Get-FileHash $modelFile -Algorithm SHA256).Hash -ne '281cebca8662831adb987a874bdcb36e73f5b1c6dc5ee5878f305e985625d99b') { throw 'Checkpoint không hợp lệ' }
```

Với bản native, có thể đặt `FACE_CHECKPOINT` trong `.env` bằng đường dẫn tuyệt đối tới file đã xác minh.

**Chạy và dừng.** Mở `START_LOCAL.bat` hoặc chạy `& .\scripts\start_server.ps1`. Truy cập [Local](http://127.0.0.1:8081/login). Dùng `STOP.bat` với launcher, hoặc Ctrl+C tại terminal chạy thủ công.

**Lưu trữ.** Mặc định `instance/facetrack.sqlite3`. Local hoạt động trên máy chủ, thuận tiện khi demo trực tiếp và cần checkpoint khi sử dụng AI. Dừng các tiến trình đang dùng DB trước khi sao lưu offline; dùng SQLite Backup API để sao lưu DB đang ghi ở chế độ WAL.

## Ngrok

**Điều kiện.** Hoàn tất cài Local, có Internet và ngrok v3 đã xác thực. Cấu hình Authtoken ngoài repo, tắt Full Capture trong Dashboard. Hostname được lấy từ `NGROK_HOST` trong `facetrack/tunnel.py`; domain cấp cho bản demo phải khớp chính xác. [Chính sách quan sát dữ liệu](https://ngrok.com/docs/gateway/security-dev-productivity/what-data-ngrok-can-see)

**Chạy và dừng.** Mở `START.bat` và dùng URL HTTPS do launcher hiển thị. Để chạy thủ công, mở hai terminal:

```powershell
& .\scripts\start_server.ps1 -Mode Ngrok
```

```powershell
ngrok http http://127.0.0.1:8080 --url https://expulsion-booth-vocation.ngrok-free.dev --inspect=false
```

Truy cập [URL Ngrok cấu hình hiện tại](https://expulsion-booth-vocation.ngrok-free.dev/login) khi agent đang chạy. Dừng bằng `STOP.bat` với launcher hoặc Ctrl+C ở terminal agent trước, rồi tại terminal Waitress.

**Lưu trữ.** Dùng SQLite và checkpoint native. HTTPS cho phép demo từ xa, phụ thuộc Internet, agent và máy chủ Windows. Origin chỉ nghe loopback; tránh công khai cổng nội bộ.

## Docker Local

**Điều kiện.** Docker Desktop với Linux containers, mạng để build lần đầu và checkpoint ở đường dẫn chuẩn nếu dùng AI. Compose giới hạn service ở 2 CPU, 2 GiB RAM và bind loopback.

**Chạy và dừng.** Mở `START_DOCKER.bat`. Nếu DB mới, dùng lệnh tạo Super Admin do launcher hiển thị hoặc lệnh sau khi service đã chạy:

```powershell
docker --context desktop-linux compose -p facetrack-ai exec web python -m flask --app facetrack.docker_local:create_docker_app create-admin --owner
```

Truy cập [Docker Local](http://127.0.0.1:8082/login). Dùng `STOP_DOCKER.bat` để dừng. Checkpoint được nhập từ file đã xác minh. Có thể kiểm tra `/healthz` và `/readyz/ai`.

**Lưu trữ.** Named volume `database` gắn ở `/app/instance`, chứa DB và khóa phiên. Volume `models` gắn ở `/models`. Dừng hoặc tạo lại container giữ dữ liệu khi dùng lại đúng volume. Docker cô lập môi trường và phụ thuộc Docker Desktop cùng tài nguyên máy chủ.

## Railway Cloud

**Điều kiện.** Project Railway được phép sử dụng, quyền repo và quyền vận hành service. Bản demo công khai tại [FaceTrack AI trên Railway](https://facetrack-ai-production.up.railway.app/login). Trial cấp credit 5 USD một lần trong tối đa 30 ngày. Thời gian chạy còn phụ thuộc mức tiêu thụ tài nguyên. Kiểm tra Usage trên Dashboard. [Điều kiện Trial](https://docs.railway.com/pricing/free-plan)

**Cấu hình.** Dùng Dockerfile tại root repo, một replica. Trong service đặt Start Command thành `python -m facetrack.cloud_demo`. Đặt `FACETRACK_CLOUD_HOST` bằng chính xác hostname Railway được cấp, `SECRET_KEY` ngẫu nhiên độc lập tối thiểu 32 ký tự trong Variables và Healthcheck Path là `/healthz`. Waitress đọc `PORT`, mặc định 8080. Startup tự migrate DB, tải và kiểm tra checkpoint rồi nạp AI.

Tại console được cấp quyền của service, tạo chủ hệ thống cho DB mới:

```bash
python -m flask --app facetrack.cloud_demo:create_demo_app create-admin --owner
```

Kiểm tra `/healthz` và `/readyz/ai` trước khi dùng camera. Khi kết thúc demo, người vận hành có quyền dừng deployment từ Dashboard và kiểm tra Usage.

**Lưu trữ.** SQLite tại `/app/instance/cloud-demo.sqlite3` và cache `/models` nằm trên filesystem tạm. Dữ liệu có thể mất khi restart hoặc thay container. Demo truy cập từ xa mà không cần laptop làm máy chủ, nhưng phụ thuộc tài nguyên, kết nối và vòng đời Trial.

## Cloudflare Quick Tunnel dự phòng

Để vận hành launcher dự phòng, cài `cloudflared` hoặc đặt bản Windows x64 đã xác minh ở `instance/tools/cloudflared.exe`. Chạy `& .\scripts\start_tunnel.ps1`, xác nhận bằng `MO TUNNEL`, rồi chạy `& .\scripts\start_server.ps1 -Mode Tunnel -TunnelHost '<hostname>.trycloudflare.com'` với hostname vừa được cấp. Tunnel dùng cổng 8080 và HTTPS. Dừng bằng Ctrl+C ở terminal tunnel trước rồi dừng origin. Dùng một tunnel tại một thời điểm trên cổng này.

## Sao lưu và khôi phục Docker

Tạo snapshot nhất quán bằng SQLite backup API, rồi chép snapshot ra vị trí sao lưu được kiểm soát. Ví dụ sau dùng thư mục tạm trong container và tên đích mới trên máy:

```powershell
docker --context desktop-linux compose -p facetrack-ai exec -T web python -c "import sqlite3; src=sqlite3.connect('file:/app/instance/facetrack.sqlite3?mode=ro', uri=True); dst=sqlite3.connect('/tmp/facetrack-backup.sqlite3'); src.backup(dst); assert dst.execute('PRAGMA integrity_check').fetchone()[0]=='ok'; dst.close(); src.close()"
if ($LASTEXITCODE -ne 0) { throw 'SQLite backup failed' }
$backupPath = Join-Path $PWD ("backups/docker-facetrack-" + (Get-Date -Format 'yyyyMMdd-HHmmss') + ".sqlite3")
New-Item -ItemType Directory -Force (Split-Path $backupPath) | Out-Null
$encoded = docker --context desktop-linux compose -p facetrack-ai exec -T web python -c "from base64 import b64encode; from pathlib import Path; print(b64encode(Path('/tmp/facetrack-backup.sqlite3').read_bytes()).decode('ascii'))"
if ($LASTEXITCODE -ne 0 -or -not $encoded) { throw 'Backup export failed' }
$bytes = [Convert]::FromBase64String(($encoded -join ''))
$output = [IO.File]::Open($backupPath, [IO.FileMode]::CreateNew)
try { $output.Write($bytes, 0, $bytes.Length) } finally { $output.Dispose() }
Remove-Variable encoded, bytes
docker --context desktop-linux compose -p facetrack-ai exec -T web rm -f /tmp/facetrack-backup.sqlite3
```

Tmpfs giới hạn 32 MiB. Đọc snapshot qua `exec` vì `docker compose cp` không đọc được tệp trên mount tmpfs trong cấu hình đã thử. PowerShell thu Base64 vào biến và giải mã trực tiếp thành file, không in dữ liệu ra terminal. Base64 chỉ dùng để truyền byte. Với DB lớn hơn, dùng một thư mục backup được gắn riêng hoặc backup offline sau khi dừng FaceTrack. Bản backup chứa embedding và dữ liệu định danh. Hạn chế quyền truy cập, mã hóa khi lưu, kiểm restore vào volume mới trước khi dùng dữ liệu khôi phục. Các phiên đăng nhập cũ có thể cần đăng nhập lại nếu restore sang volume có khóa phiên khác.

### Khôi phục vào project riêng

Chạy từ thư mục dự án sau khi thay đường dẫn snapshot và chọn cổng loopback trống. Dùng image tương thích với revision của snapshot. Project mới có volume riêng và chỉ nhận snapshot qua bind mount chỉ đọc. URI `immutable=1` chỉ dành cho snapshot SQLite Backup API đã hoàn tất và không đổi trong lúc restore. Lệnh kiểm tra đích trống trước khi ghi. Nếu một lần khôi phục thất bại sau khi tạo DB mới, hãy dùng project mới cho lần thử tiếp theo.

```powershell
$restoreProject = 'facetrack-restore-' + (Get-Date -Format 'yyyyMMddHHmmss')
$env:COMPOSE_DISABLE_ENV_FILE = '1'
$env:FACETRACK_DOCKER_PORT = '8083'
$snapshot = (Resolve-Path 'backups/<ten-snapshot>.sqlite3').Path
$model = (Resolve-Path 'instance/torch/checkpoints/20180402-114759-vggface2.pt').Path
docker --context desktop-linux compose -p $restoreProject run --rm --no-deps -T --volume "${snapshot}:/backup.sqlite3:ro" web python -c "import sqlite3; from pathlib import Path; dest=Path('/app/instance/facetrack.sqlite3'); assert not dest.exists() and not Path('/app/instance/docker-secret').exists(), 'Restore target must be empty'; source=sqlite3.connect('file:/backup.sqlite3?mode=ro&immutable=1',uri=True); target=sqlite3.connect(dest); source.backup(target); assert target.execute('PRAGMA integrity_check').fetchall()==[('ok',)]; assert target.execute('PRAGMA foreign_key_check').fetchall()==[]; target.close(); source.close()"
if ($LASTEXITCODE -ne 0) { throw 'Restore validation failed' }
docker --context desktop-linux compose -p $restoreProject run --rm --no-deps -T --volume "${model}:/checkpoint.pt:ro" web python -m facetrack.docker_local import-model /checkpoint.pt
if ($LASTEXITCODE -ne 0) { throw 'Model import failed' }
docker --context desktop-linux compose -p $restoreProject up -d --no-build --wait --wait-timeout 120 web
if ($LASTEXITCODE -ne 0) { throw 'Restored application failed to start' }
```

Kiểm tra `/healthz`, `/readyz/ai`, đăng nhập và đối chiếu hồ sơ, lịch sử, thống kê ở cổng restore. Project mới tạo khóa phiên ngẫu nhiên nên cần đăng nhập lại. Lưu tệp khóa phiên riêng qua kênh bảo mật nếu quy trình vận hành có yêu cầu giữ phiên qua khôi phục. Để dừng bản restore, chạy `docker --context desktop-linux compose -p $restoreProject stop web`. Giữ project gốc, volume gốc và bản backup cho đến khi xác nhận kết quả.
