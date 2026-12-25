# FaceTrack AI · Docker Local

Docker Desktop chạy image Linux amd64 với Python 3.11, OpenCV headless và PyTorch CPU-only. Waitress chạy một tiến trình, sáu luồng và dùng chung một bộ model. Trình duyệt truy cập camera và gửi ảnh cùng origin. Docker publish `127.0.0.1:8082` tới cổng 8080 trong container. Cấu hình cấp 2 vCPU, 2 GiB RAM, UID/GID 10001 và filesystem image chỉ đọc. Hai volume ghi riêng cho SQLite và model. Chi phí dịch vụ bổ sung 0 đồng trên máy hiện có.

## Khởi động trên Windows

1. Mở Docker Desktop ở chế độ Linux containers. Kiểm tra cổng 8082 trống. Nếu cần, đặt `$env:FACETRACK_DOCKER_PORT = '8083'` trong PowerShell rồi gọi launcher từ cửa sổ đó.
2. Chuẩn bị checkpoint VGGFace2 đã xác minh tại `instance/torch/checkpoints/20180402-114759-vggface2.pt`. Đây là cùng tệp mà bản web native sử dụng. Launcher xác minh SHA-256 và nhập cache qua bind mount chỉ đọc. Cache hợp lệ được tái sử dụng. Nguồn dành cho máy mới là asset `20180402-114759-vggface2.pt` của facenet-pytorch, đối chiếu digest trong `facetrack/ai/desktop_adapter.py`. Bản Docker đọc checkpoint đã chuẩn bị tại máy, nên khởi động lại không cần tải mạng.
3. Chạy `START_DOCKER.bat`. Build đầu cần mạng để lấy image nền và wheel. Build sau dùng cache. Launcher chờ health check rồi mở trang trên loopback.
4. Khi launcher báo chưa có Super Admin, chạy lệnh bên dưới trong thư mục dự án. Nhập tên tài khoản và mật khẩu tối thiểu 12 ký tự ở prompt ẩn. Launcher không tự tạo tài khoản.

```powershell
docker --context desktop-linux compose -p facetrack-ai exec web python -m flask --app facetrack.docker_local:create_docker_app create-admin --owner
```

Mở `http://127.0.0.1:8082`, đăng nhập, tạo đơn vị và tài khoản quản lý rồi mở luồng camera. Khi trình duyệt hỏi, cấp quyền camera cho origin loopback. Nếu quyền đã bị chặn, chỉnh lại quyền site rồi tải lại. Loopback HTTP là ngữ cảnh an toàn cho camera trên trình duyệt hỗ trợ. Cookie phiên có HttpOnly/SameSite và dùng HTTP trên loopback. Không cấu hình Docker Local để truy cập từ mạng ngoài.

## Kiểm tra, dừng và nạp checkpoint thủ công

```powershell
docker --context desktop-linux compose -p facetrack-ai ps
docker --context desktop-linux compose -p facetrack-ai logs --tail 100 web
Invoke-RestMethod http://127.0.0.1:8082/healthz
Invoke-RestMethod http://127.0.0.1:8082/readyz/ai
.\STOP_DOCKER.bat
```

`/healthz` kiểm tra ứng dụng và truy vấn SQLite. `/readyz/ai` trả 200 sau khi model được tải, 503 khi cache chưa có. Nếu đã có checkpoint nhưng startup báo lỗi model, kiểm tra log và nhập lại bản đúng digest. Để nhập thủ công từ vị trí khác khi image đã được build, chạy từ thư mục dự án:

```powershell
$model = (Resolve-Path 'instance/torch/checkpoints/20180402-114759-vggface2.pt').Path
docker --context desktop-linux compose -p facetrack-ai run --rm --no-deps -T --volume "${model}:/checkpoint.pt:ro" web python -m facetrack.docker_local import-model /checkpoint.pt
docker --context desktop-linux compose -p facetrack-ai restart web
```

## Lưu trữ và sao lưu

| Volume | Nội dung |
| --- | --- |
| `facetrack-ai_database` | SQLite, WAL, SHM, face embeddings và khóa phiên được tạo ngẫu nhiên trong lần chạy đầu. Tự chạy migration khi khởi động, khóa liên tiến trình suốt vòng đời server. |
| `facetrack-ai_models` | Checkpoint VGGFace2 đã kiểm SHA-256. Trọng số MTCNN nằm trong gói facenet-pytorch. |

Restart, recreate, rebuild và launcher Stop giữ volume. DB Docker bắt đầu riêng, không mount SQLite Windows. Draft đăng ký và trạng thái xác nhận nhiều khung nằm trong bộ nhớ và cần bắt đầu lại sau restart.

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

## Xử lý lỗi

- Docker Engine không khả dụng. Mở Docker Desktop và kiểm tra `docker --context desktop-linux info`.
- Cổng đã dùng. Chọn cổng loopback khác bằng `FACETRACK_DOCKER_PORT`; dùng cùng URL khi kiểm tra.
- Service unhealthy hoặc thoát. Xem log để phân biệt lỗi volume, migration, thiếu bộ nhớ hoặc checksum. Volume mới do Compose tạo sẽ nhận quyền của thư mục trong image.
- Dependency tải lỗi. Kiểm tra mạng tới Docker Hub, PyPI và CPU wheel index của PyTorch rồi chạy lại launcher.
- Windows báo không tìm thấy Docker CLI trong PowerShell. Dùng launcher hoặc thêm thư mục `C:\Program Files\Docker\Docker\resources\bin` vào PATH của phiên hiện tại.

[Kết quả kiểm thử](DOCKER_TEST_REPORT.md) · [Báo cáo lưu trữ](DOCKER_STORAGE_REPORT.md)
