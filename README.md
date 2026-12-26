# FaceTrack AI

**Đề tài Đồ án I:** Xây dựng hệ thống điểm danh sinh viên bằng nhận diện khuôn mặt.

FaceTrack AI hỗ trợ ghi nhận và tra cứu điểm danh theo lớp bằng webcam, với dữ liệu được quản lý theo từng đơn vị.

## Chức năng chính

Người quản lý đăng ký khuôn mặt với sự đồng ý của sinh viên, mở trạm điểm danh theo lớp, rồi tra cứu lịch sử và xuất báo cáo Excel. Super Admin quản lý các đơn vị và tài khoản. Dữ liệu nghiệp vụ được giới hạn theo đơn vị đang làm việc.

## Kiến trúc tổng quan

Trình duyệt thu ảnh từ webcam và gửi đến ứng dụng Flask qua Waitress. Máy chủ nhận diện trên CPU, kiểm tra quyền và ghi kết quả vào SQLite. Giao diện hiển thị tiến độ và kết quả do máy chủ trả về.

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

## Cài đặt và chạy nhanh

Chuẩn bị Windows, Python 3.11 x64 và trình duyệt hỗ trợ webcam. Nếu chọn Docker Local, cần Docker Desktop chạy Linux containers.

1. Tải mã nguồn hoặc clone repository. [GitHub](https://github.com/VPATuan/FaceTrack-AI)
2. Từ thư mục dự án, chạy `INSTALL.bat` để tạo môi trường web và khởi tạo tài khoản quản trị cho DB mới.
3. Chuẩn bị checkpoint nếu cần nhận diện. Mở `START_LOCAL.bat`, vào trang đăng nhập và cấp quyền camera khi sử dụng. Dùng `STOP.bat` để dừng. [Cài đặt từng phương thức](docs/DEPLOYMENT_GUIDE.md)

## Các phương thức triển khai

| Hướng | Phương thức | Địa chỉ |
| --- | --- | --- |
| Máy chủ cục bộ | Local | [127.0.0.1:8081](http://127.0.0.1:8081) |
| Máy chủ cục bộ | Ngrok, cần máy chủ và agent đang chạy | [Tên miền Ngrok](https://expulsion-booth-vocation.ngrok-free.dev) |
| Docker Local | Docker Desktop | [127.0.0.1:8082](http://127.0.0.1:8082) |
| Cloud | Railway, phụ thuộc hạn mức dịch vụ | [Bản demo Railway](https://facetrack-ai-production.up.railway.app) |

## Kiểm thử

Sau khi cài môi trường web, chạy từ thư mục dự án:

```powershell
& .\.venv-web\Scripts\python.exe -B -m unittest discover -s tests -v
```

Bộ kiểm thử dùng SQLite cô lập và ảnh tổng hợp. Báo cáo ghi phạm vi các ca dùng Mock AI và số đo trên mô hình thật. [Báo cáo kiểm thử](docs/TEST_REPORT.md)

## Hạn chế và hướng phát triển

Hệ thống chưa kiểm tra chống phát lại ảnh hoặc video. SQLite Cloud dùng lưu trữ tạm. Các hướng phát triển gồm đánh giá sai số nhận diện, kiểm thử nhiều trạm và xác minh lưu trữ bền vững trên Cloud.

## Tài liệu

- [Yêu cầu hệ thống](REQUIREMENTS.md)
- [Kiến trúc và dữ liệu](ARCHITECTURE.md)
- [Hướng dẫn sử dụng](docs/USER_GUIDE.md)
- [Hướng dẫn triển khai](docs/DEPLOYMENT_GUIDE.md)
- [Mô hình mạng](docs/NETWORK.md)
- [Báo cáo kiểm thử](docs/TEST_REPORT.md)

Thông tin giấy phép các tài nguyên đóng gói được lưu cùng [Bootstrap](facetrack/static/vendor/BOOTSTRAP-LICENSE.txt), [Chart.js](facetrack/static/vendor/CHARTJS-LICENSE.txt) và [Be Vietnam Pro](facetrack/static/fonts/OFL.txt). Trọng số VGGFace2 sử dụng bản phát hành của [facenet-pytorch](https://github.com/timesler/facenet-pytorch/releases/tag/v2.2.9).

## Thông tin đồ án

- **Sinh viên thực hiện:** Vũ Phú Anh Tuấn – 20233703.
- **Giảng viên hướng dẫn:** TS. Phạm Doãn Tĩnh.
- **Đơn vị:** Trường Điện – Điện tử, Đại học Bách khoa Hà Nội.
