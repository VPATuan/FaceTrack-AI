# Mạng và giao tiếp Client–Server

Trình duyệt là client. Waitress và Flask là server. Client gửi request và hiển thị phản hồi. Các URL trang, tài nguyên và API dùng cùng origin, tức cùng giao thức, hostname và cổng.

**GET** đọc trang hoặc trạng thái. **POST** gửi biểu mẫu, khung hình hoặc yêu cầu ghi nghiệp vụ. Trình duyệt lấy ảnh từ webcam sau khi người dùng cấp quyền rồi gửi tệp ảnh theo `multipart/form-data`. Server kiểm tra phiên, CSRF, tệp và phạm vi đơn vị. Trạm và luồng đăng ký đọc phản hồi JSON để hiển thị tiến độ, kết quả hoặc lỗi. Quyết định ghi dữ liệu thuộc máy chủ.

AI Adapter nhận diện trên máy chủ. Dịch vụ nghiệp vụ kiểm tra quyền trước khi truy vấn hoặc ghi SQLite qua SQLAlchemy. Trình duyệt nhận kết quả từ Flask qua cùng kết nối ứng dụng.

**HTTP** truyền trực tiếp. **HTTPS** dùng TLS để bảo vệ đường truyền tới điểm kết thúc TLS. Camera trình duyệt dùng secure context, gồm HTTPS hoặc loopback được trình duyệt coi là an toàn. **IP** xác định địa chỉ mạng. **Port** xác định đầu nghe của dịch vụ. `127.0.0.1` là địa chỉ loopback, chỉ truy cập trên cùng máy.

| Chế độ | Đường đi request | Cổng và phạm vi |
| --- | --- | --- |
| Local | Trình duyệt → Waitress → Flask | HTTP đến `127.0.0.1:8081` |
| Ngrok | Trình duyệt → biên HTTPS Ngrok → agent Windows → Waitress | HTTPS công khai; origin HTTP loopback `127.0.0.1:8080` |
| Docker Local | Trình duyệt → cổng loopback của host → Waitress trong container | Host mặc định `127.0.0.1:8082`, container `8080` |
| Railway Cloud | Trình duyệt → ingress HTTPS Railway → Waitress trong container | HTTPS công khai; Waitress nghe `0.0.0.0:$PORT` trong container |

Ngrok và Railway kết thúc TLS tại hạ tầng nhà cung cấp. Hostname công khai phải khớp cấu hình, cookie phiên dùng Secure. Ngrok chỉ tin thông tin proxy đã cấu hình qua một hop loopback. Railway bỏ forwarded headers không tin cậy và cấu hình scheme HTTPS cho ứng dụng. Local và Docker Local giới hạn truy cập theo loopback. Xem [cấu hình và địa chỉ](DEPLOYMENT_GUIDE.md).
