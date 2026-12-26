# FaceTrack AI · Hướng dẫn Cloud Demo có điều kiện

Task 9 chuẩn bị phương án B trên Railway Trial. Bản demo hiện có tại [FaceTrack AI trên Railway](https://facetrack-ai-production.up.railway.app). Demo độc lập với laptop khi service đang hoạt động. Trial giới hạn bởi credit một lần và 30 ngày. SQLite dùng filesystem tạm, có thể mất dữ liệu khi restart, thay container hoặc redeploy. Dùng dữ liệu tổng hợp khi thử. [Báo cáo khả thi](CLOUD_FEASIBILITY_REPORT.md) · [Kết quả xác minh hiện tại](FINAL_TEST_REPORT.md)

## Điều kiện trước khi mở demo

1. Sau khi chủ dự án chấp thuận dùng Trial, truy cập Railway, chọn đăng nhập hoặc tạo tài khoản Free Trial. Kiểm tra màn hình **Plans / Usage** hiển thị Trial, credit còn đủ và không yêu cầu thẻ. Dừng nếu có thẻ, chuyển gói hoặc điều khoản có khả năng tính tiền. Không chọn Hobby/Pro hay nạp credit. [Railway](https://railway.com/) · [Điều kiện Trial](https://docs.railway.com/pricing/free-plan)
2. Xin xác nhận riêng trước khi cấp quyền GitHub hoặc cập nhật branch lên GitHub. Cài Railway GitHub App chỉ cho repo private đã được chủ repo phê duyệt. Kiểm tra cây file và phạm vi lịch sử trước khi gửi. Không công khai repo hay image. Các file Task 7–9 hiện trong workspace cần có trên branch được phê duyệt trước khi Railway build. Không gửi token qua chat, log hay Git. [Kết nối repo](https://docs.railway.com/services)
3. Nếu có Full Trial, xác nhận service tải được checkpoint từ GitHub Release chính thức và ngân sách đủ cho một phiên demo ngắn. GitHub verification và outbound có thể bị giới hạn trên Limited Trial. Chỉ dùng checkpoint đúng digest, và xác minh quyền sử dụng trọng số cho bản demo trước khi mở dịch vụ. [Nguồn checkpoint](https://github.com/timesler/facenet-pytorch/releases/tag/v2.2.9)

## Cấu hình sau khi được phép

| Mục | Giá trị |
| --- | --- |
| Project/Service | Project mới, **New → GitHub Repo**, chọn đúng repo và nhánh demo được duyệt, root repo. Dùng Dockerfile hiện tại, Linux amd64. Không bật PR environments thêm. |
| Start Command | `python -m facetrack.cloud_demo`. Chỉ override lệnh trong service Railway; Docker Local vẫn dùng lệnh mặc định trong Dockerfile. |
| Compute | Một replica, thử ở mức 1 GB RAM và một CPU nếu Dashboard hỗ trợ đặt giới hạn. CPU-only wheel hiện tại, đặt `OMP_NUM_THREADS=1`. Hạn mức CPU chia sẻ thực tế cần đo. Không thêm database service, volume hay tài nguyên ngoài demo đã duyệt. |
| Networking | Generate Domain trong Public Networking, đặt `FACETRACK_CLOUD_HOST` đúng hostname Railway vừa cấp, không scheme, cổng hoặc wildcard. Waitress bind `0.0.0.0:$PORT`, 8080 khi không có biến. Provider phải là cổng HTTPS duy nhất từ Internet, không publish origin HTTP trực tiếp. |
| Health và shutdown | Dùng `/healthz` trong Deploy Healthcheck, ngân sách startup thử 120 giây nếu cấu hình cho phép; xem `/readyz/ai` trước khi mở camera. Process xử lý SIGTERM qua Waitress. Nếu provider cho phép, cấu hình `RAILWAY_DEPLOYMENT_DRAINING_SECONDS=45` và xác minh lúc dừng. |
| Secrets | Thêm `SECRET_KEY` ngẫu nhiên độc lập (từ 32 ký tự) vào Variables/Secrets của service. Tự đặt trong dashboard. Ingress kết thúc TLS; WSGI dùng scheme HTTPS, cookie Secure/HttpOnly/SameSite=Lax, CSRF và kiểm tra phiên trong DB. Host healthcheck chỉ được vào health endpoint, không tin forwarded headers do client cung cấp. |
| SQLite và model | Tự migrate `/app/instance/cloud-demo.sqlite3` độc lập, bật WAL, không nhận URL DB thật. Giữ một process để chia sẻ draft/AI lock. Runtime tải checkpoint upstream cố định khi cache vắng và xác minh SHA-256 trước inference. Cache `/models`, database và draft không được cam kết bền vững. |

Đặt các biến và healthcheck trước khi chấp nhận **Deploy**. Tắt mọi luồng auto-deploy nếu chưa được phép và theo dõi Usage trong lúc demo. Khả năng HTTPS, build resources, cấp quota và domain phải được đối chiếu lại trên dashboard thật. Lệnh tạo Super Admin khi remote console của dự án đã được cấp quyền:

```bash
python -m flask --app facetrack.cloud_demo:create_demo_app create-admin --owner
```

Dùng mật khẩu riêng cho bản demo qua prompt ẩn. Nếu không có kênh console phù hợp để nhập mật khẩu, dừng bước mở demo. Không hardcode tài khoản hay dùng secret của bản Local. Có tài khoản và health/AI ready rồi mới mở URL HTTPS được dashboard cấp. [Health checks](https://docs.railway.com/deployments/healthchecks) · [Public networking](https://docs.railway.com/networking/public-networking) · [Giới hạn chi phí](https://docs.railway.com/pricing/cost-control)

## Kiểm tra khi được phê duyệt triển khai

- Xác minh trạng thái credit, source repo, build, deploy và TLS. Đo startup và cold start sau khi sleep. Kiểm tra app health, model readiness, Torch CPU-only, log và peak RAM/CPU lúc load và suy luận.
- Mở URL HTTPS trực tiếp. Test secure context và camera giả lập; thử login, Secure cookie, CSRF, session replacement và phân quyền tổ chức. Chỉ gửi fixture tổng hợp. Tránh dùng webcam có hình người thật.
- Dùng fixture để kiểm luồng 20 mẫu, xác nhận nhiều khung, chống ghi trùng và giữ mốc đầu. Nếu fixture chỉ đạt nhánh NO_FACE, ghi kết quả đó riêng. Không công bố thành công nhận diện/kiosk trên ảnh hợp lệ nếu mới thử bằng AI giả lập. So sánh timeout frontend đăng ký 22 giây và kiosk 35 giây với độ trễ thực tế.
- Kiểm thử restart/redeploy và ghi rõ dữ liệu nào đã mất. Ghi startup, warm/cold latency, peak RAM, CPU và đường truyền so với Windows, Ngrok và Docker Local nếu có số đo từng môi trường. Kết thúc demo khi đủ bằng chứng hoặc sắp hết credit. Nếu Trial không đạt điều kiện, chọn C và tiếp tục dùng [Docker Local](DOCKER_DEPLOYMENT_GUIDE.md).
