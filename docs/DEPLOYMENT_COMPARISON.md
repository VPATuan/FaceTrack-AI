# So sánh bốn phương thức triển khai

| Chế độ | Đường truy cập và khởi động | Dữ liệu và AI | Bằng chứng |
| --- | --- | --- | --- |
| Local | `START_LOCAL.bat`, Waitress trên `http://127.0.0.1:8081` | SQLite trên máy, checkpoint cục bộ, model nạp khi cần | Hồi quy Windows và Waitress loopback |
| Ngrok | `START.bat`, HTTPS qua agent tới Waitress loopback cổng 8080 | Cùng SQLite và checkpoint native theo cấu hình mặc định, cần máy demo và agent hoạt động | Chính sách host/proxy và các luồng ứng dụng được kiểm qua origin mô phỏng |
| Docker Local | `START_DOCKER.bat`, mặc định `http://127.0.0.1:8082` | Hai named volume độc lập cho SQLite và checkpoint, khóa phiên lưu cùng DB volume | Build Linux amd64, hồi quy Linux, migration và snapshot trên volume thử |
| Railway Cloud | Dockerfile chung, chạy `python -m facetrack.cloud_demo`, HTTPS qua ingress | SQLite tạm riêng, một replica, tải checkpoint cố định và nạp AI trước khi phục vụ | Ba GET HTTPS đạt 200. Login, webcam và điểm danh đầu tiên do người dùng xác nhận |

Local và Docker Local dùng HTTP trên loopback. Hai chế độ public dùng cookie Secure và hostname chính xác. Các chế độ dùng chung app factory, migration, API, UI và pipeline AI. Mỗi môi trường cần giữ bí mật phiên riêng phù hợp với phạm vi của nó. Việc dùng chung schema không tự đồng bộ dữ liệu.

Railway Trial có credit một lần **5 USD trong tối đa 30 ngày**. CPU, RAM và egress tiêu thụ credit, nên thời gian chạy thực tế có thể ngắn hơn. Đợt kiểm tra không truy cập Dashboard để xác nhận credit còn lại hoặc số tiền đã sử dụng. Hạn mức của Free plan sau Trial khác hạn mức Trial. [Chính sách Railway](https://docs.railway.com/pricing/free-plan)

Xem [hướng dẫn cài đặt](../README.md) và [kết quả kiểm thử](FINAL_TEST_REPORT.md).
