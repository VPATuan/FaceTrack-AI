# FaceTrack AI

FaceTrack AI là đồ án DA1 tại Đại học Bách khoa Hà Nội, hỗ trợ quản lý sinh viên và điểm danh bằng webcam. Tác giả ghi trong hồ sơ dự án là **Vũ Phú Anh Tuấn — 20233703**.

Người quản lý đăng ký khuôn mặt với sự đồng ý của sinh viên, mở trạm điểm danh theo lớp, rồi tra cứu lịch sử và xuất báo cáo Excel. Super Admin quản lý các đơn vị và tài khoản. Dữ liệu nghiệp vụ được giới hạn theo đơn vị đang làm việc.

## Công nghệ và cấu trúc

| Thành phần | Công nghệ và vị trí |
| --- | --- |
| Giao diện web | Jinja, Bootstrap 5, JavaScript và Chart.js trong `facetrack/templates/` và `facetrack/static/` |
| Máy chủ | Flask, Waitress, Flask-Login và Flask-WTF. Blueprint và service nằm trong `facetrack/` |
| Nhận diện | MTCNN, InceptionResnetV1 với trọng số VGGFace2, PyTorch CPU. Adapter trong `facetrack/ai/` |
| Lưu trữ | SQLite, SQLAlchemy và Alembic. Lược đồ và migration nằm trong `facetrack/models.py` và `migrations/` |
| Vận hành | Launcher Windows, `scripts/`, Dockerfile và Compose |
| Kiểm thử | `tests/` dùng unittest |
| Desktop | `main.py`, `UI/`, `cam/` và `collector/` |

## Chạy nhanh

Trên Windows đã cài Python 3.11 x64, chạy `INSTALL.bat` để chuẩn bị môi trường web và tạo tài khoản quản trị cho DB mới. Chuẩn bị checkpoint nếu cần nhận diện rồi mở `START_LOCAL.bat`. Truy cập [trang đăng nhập Local](http://127.0.0.1:8081/login). Dùng `STOP.bat` để dừng.

Các lựa chọn còn lại là Ngrok, Docker Local và Railway Cloud. Xem [hướng dẫn triển khai](docs/DEPLOYMENT_GUIDE.md) để biết địa chỉ, biến cấu hình, cách chuẩn bị checkpoint và lưu trữ của từng chế độ.

## Tài liệu

- [Yêu cầu hệ thống](REQUIREMENTS.md)
- [Kiến trúc và dữ liệu](ARCHITECTURE.md)
- [Hướng dẫn sử dụng](docs/USER_GUIDE.md)
- [Hướng dẫn triển khai](docs/DEPLOYMENT_GUIDE.md)
- [Mô hình mạng](docs/NETWORK.md)
- [Báo cáo kiểm thử](docs/TEST_REPORT.md)

Thông tin giấy phép các tài nguyên đóng gói được lưu cùng [Bootstrap](facetrack/static/vendor/BOOTSTRAP-LICENSE.txt), [Chart.js](facetrack/static/vendor/CHARTJS-LICENSE.txt) và [Be Vietnam Pro](facetrack/static/fonts/OFL.txt). Trọng số VGGFace2 sử dụng bản phát hành của [facenet-pytorch](https://github.com/timesler/facenet-pytorch/releases/tag/v2.2.9).
