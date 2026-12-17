# Chạy FaceTrack AI trong PyCharm trên Windows

## Môi trường web

Mở dự án `D:\DA1`. Môi trường web dùng Python 3.11, tách gói khỏi desktop. Nếu cần tái tạo môi trường, mở PowerShell ở thư mục dự án và chạy:

```powershell
& .\.venv\Scripts\python.exe -m venv .venv-web
& .\.venv-web\Scripts\python.exe -m pip install -r requirements.txt -r requirements-ai.txt
& .\.venv-web\Scripts\python.exe -m pip check
```

Tạo `.env` từ `.env.example` nếu chưa có. Tạo secret ngẫu nhiên và dán vào trường `SECRET_KEY` trong `.env`. Giữ `FACETRACK_ENV=development` cho HTTP local.

```powershell
& .\.venv-web\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))"
```

## Cơ sở dữ liệu và tài khoản

```powershell
& .\.venv-web\Scripts\python.exe -m flask --app wsgi db upgrade
& .\.venv-web\Scripts\python.exe -m flask --app wsgi create-admin
```

CLI hỏi tên đăng nhập, mật khẩu và xác nhận qua prompt ẩn. Chọn mật khẩu từ 12 đến 128 ký tự. Database mặc định là `instance/facetrack.sqlite3` cho cả phát triển và demo. Phương án Quick Tunnel dùng launcher Waitress riêng, mô tả tại [kiến trúc triển khai](../ARCHITECTURE.md#7-bảo-mật-và-vận-hành).

## Run Configuration

Trong **Run → Edit Configurations**, thêm cấu hình **Python** với các giá trị sau.

| Trường | Giá trị |
| --- | --- |
| Name | FaceTrack AI (Local) |
| Run target | Module name |
| Module name | `flask` |
| Parameters | `--app wsgi run --host 127.0.0.1 --port 5000 --no-reload` |
| Python interpreter | `D:\DA1\.venv-web\Scripts\python.exe` |
| Working directory | `D:\DA1` |

Flask CLI đọc `.env` từ thư mục làm việc. Mở `http://127.0.0.1:5000/` và đăng nhập bằng Admin đã tạo. Có thể chạy cùng cấu hình từ Terminal:

```powershell
& .\.venv-web\Scripts\python.exe -m flask --app wsgi run --host 127.0.0.1 --port 5000 --no-reload
```

Cấu hình desktop tiếp tục dùng `main.py`, thư mục làm việc `D:\DA1` và interpreter `D:\DA1\.venv\Scripts\python.exe`.

Trong trang Quản trị, Admin có thể quản lý tài khoản Employee và đăng ký mẫu mặt. Nhân viên phải đổi mật khẩu tạm trước khi truy cập nghiệp vụ. Xem [hướng dẫn thử webcam và chuẩn bị trọng số](WEBCAM_TEST.md). Check-in, Check-out và báo cáo sẽ được bổ sung ở các mốc tiếp theo. Bootstrap 5.3.3 CSS được phục vụ cục bộ cùng giấy phép MIT trong thư mục static.

Chạy kiểm thử xác thực với SQLite tạm. Các test không dùng database phát triển.

```powershell
& .\.venv-web\Scripts\python.exe -B -m unittest discover -s tests -v
```
