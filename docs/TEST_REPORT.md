# Báo cáo kiểm thử FaceTrack AI

## Mục tiêu và phương pháp

Kiểm thử xác minh các luồng nghiệp vụ chính, quyền truy cập và tính nhất quán khi triển khai trên Windows hoặc Docker. Bằng chứng gồm hồi quy tự động, thử nghiệm lưu trữ, phép đo trên mô hình thật với ảnh tổng hợp và kiểm thử thủ công qua trình duyệt trên Railway.

## Hồi quy

| Môi trường | PASS | FAIL | SKIP | Thời gian |
| --- | ---: | ---: | ---: | ---: |
| Windows, `.venv-web`, Python 3.11.9 | 103 | 0 | 0 | 104,230 giây |
| Docker Linux amd64, Python 3.11.18, mạng ngoài bị tắt | 103 | 0 | 0 | 86,072 giây |

Bộ kiểm thử có **103 ca**, chạy trên hai môi trường tạo **206 lượt thực thi**. Lệnh tái lập là `python -B -m unittest discover -s tests -v` với interpreter web hoặc image Linux. `pip check` đạt. Test dùng SQLite cô lập và ảnh tổng hợp. Các ca nhận diện thành công trong suite dùng **AI giả lập**.

| Nhóm | Phạm vi xác minh |
| --- | --- |
| Tài khoản và bảo mật | Đăng nhập, vai trò, giới hạn đăng nhập, CSRF, Single Session, thu hồi phiên và cách ly đơn vị cho trang, API và Excel |
| Hồ sơ và đăng ký | Consent, đúng 20 ảnh, batch, replay, hủy, rollback, xóa mềm, khôi phục, xung đột MSSV và xác thực lại khi xóa vĩnh viễn |
| Điểm danh và báo cáo | Nhiều khung liên tiếp, quyền sau suy luận, hai trạm ghi song song, chống ghi trùng, giữ thời gian và trạng thái đầu, lịch sử và thống kê |
| Origin | Waitress loopback thật, chính sách hostname và proxy header được mô phỏng ở origin Ngrok và Quick Tunnel |

## Lưu trữ và image

Migration SQLite từ DB trống và từ `f54af8010bc1` đến `b2406e21c39a` đạt. Dữ liệu tổng hợp giữ được qua restart, stop/start, recreate, Compose down/up và rebuild với đúng volume. Backup online bằng SQLite Backup API và restore sang volume riêng giữ hồ sơ, embedding, lịch sử và thống kê. `integrity_check` trả `ok`, `foreign_key_check` không có vi phạm. Hai writer độc lập kiểm tra khóa SQLite và bảo toàn lượt ghi đầu tiên. Image Linux chạy UID 10001, Torch 2.6.0+cpu. Các thư mục DB và model runtime trống trong image và được cấp dữ liệu khi chạy.

## Railway

| GET | HTTP | Tổng thời gian một lượt qua HTTPS |
| --- | ---: | ---: |
| `/healthz` | 200 | 545,166 ms |
| `/readyz/ai` | 200 | 350,307 ms |
| `/login` | 200 | 334,152 ms |

Curl xác minh chứng chỉ. Health trả `{"status":"ok"}` và AI trả `{"status":"ready"}`. Cookie trang đăng nhập có Secure, HttpOnly, SameSite=Lax và là host-only. Số đo gồm kết nối và TLS.

**Kiểm thử thủ công qua trình duyệt.** Kết quả do người vận hành ghi nhận gồm tạo Super Admin, đăng nhập, mở webcam, nhận diện và ghi thành công một lượt điểm danh tự động. Lượt này nằm ngoài bộ hồi quy và phép đo GET.

## Hiệu năng

| Điều kiện | Phép đo và kết quả |
| --- | --- |
| Windows, fixture AI giả lập | HTTP điểm danh trung vị 19,4 ms ở Local và 19,8 ms ở origin Ngrok mô phỏng. Ghi hồ sơ SQLite 11,7 ms. Mô phỏng thu 20 ảnh mất 4,76 giây và hoàn tất sau 4,83 giây với phản hồi 45 ms. Kịch bản phản hồi 1 giây và có retry hoàn tất sau 9,03 giây. |
| Windows, mô hình thật với ảnh tổng hợp | Batch bốn ảnh trống mất 3.540,9 ms khi lạnh, gồm nạp model 3.386,3 ms; nóng trung vị 140,6 ms, tất cả NO_FACE. Embedding bốn crop tổng hợp trung vị 216,1 ms. Đối sánh 100 vector trung vị 4,35 ms. |
| Windows, bài tải Waitress 300 giây | 10 phiên giả lập, 720 lượt đọc HTTP 200, p95 39,04 ms. Trong 40 request AI sử dụng ảnh đen, 20 NO_FACE và 20 AI_BUSY; p95 nhánh hoàn tất phát hiện 106,77 ms. Nạp lần đầu 5.390,94 ms, đỉnh working set 555,03 MiB. |
| Windows, vi chuẩn mô hình thật | 30 vòng mỗi phép đo. MTCNN trên ảnh trống 640×480 p95 26,01 ms. Embedding trên crop nhiễu 160×160 p95 103,09 ms. Đỉnh working set 538,21 MiB. |
| Docker Local, 2 CPU và 2 GiB | Compose healthy lần đầu 6,916 giây, recreate sau nhập checkpoint 7,457 giây. Startup nạp model 3,365 giây. Đỉnh cgroup khi model đã nạp 468,86 MiB. |
| Docker Local, mô hình thật | Trung vị MTCNN 20,73 ms, embedding đơn 52,18 ms, batch 4 là 132,40 ms, đối sánh 100 vector 1,18 ms. Nhánh NO_FACE gồm decode 24,91 ms. 20 ảnh tổng hợp qua 5 batch đều NO_FACE, trung vị 572,76 ms. RSS đỉnh 575,09 MiB. |
| Docker Local, fixture AI giả lập | Năm POST lưu đủ 20 mẫu trong tổng 35,12 ms. Ba POST điểm danh tự động tổng 25,48 ms. POST lặp giữ kết quả cũ trong 9,07 ms. |
| Docker mô phỏng giới hạn Cloud, 1 CPU và 1 GB RAM | Mô hình thật nạp 8,419 giây. Decode và NO_FACE trung vị 39,62 ms, tối đa 110,71 ms. Embedding batch 4 trung vị 243,10 ms, tối đa 252,08 ms. Đỉnh cgroup khoảng 459,4 MiB. |

Số đo AI thật trên ảnh trống hoặc crop nhiễu đo từng bước suy luận. Kết quả mô phỏng đăng ký dùng để đánh giá luồng ứng dụng. Cả hai chưa đo độ chính xác nhận diện hoặc thời gian hoàn tất qua webcam trên tập người thật.

## Phạm vi đáp ứng và giới hạn

- Rà soát xác nhận hash mật khẩu, kiểm tra session phía máy chủ, CSRF, giới hạn payload JPEG/PNG và chặn EXIF. Docker dùng allowlist. Kiểm tra lịch sử Git có trong bản sao bàn giao theo mẫu token, private key, đường dẫn dữ liệu nhạy cảm và chữ ký SQLite. Kiểm tra image tập trung vào đường dẫn runtime. Hai phép kiểm có phạm vi giới hạn theo mẫu và vị trí đã rà soát.
- Rà soát dependency đã ghi nhận advisory ở Pillow 11.3.0 và Torch 2.6.0+cpu. Chặn EXIF và đối chiếu digest checkpoint hạn chế bề mặt tiếp cận. Công cụ kiểm tra trước ghi nhận 97 mục advisory trên Pillow, pip và setuptools; hai wheel Torch CPU không được công cụ đó đối chiếu qua PyPI. Chưa có lượt audit mới. [Pillow](https://github.com/python-pillow/Pillow/security/advisories/GHSA-wqgw-9xfh-qf2g) · [PyTorch](https://github.com/pytorch/pytorch/security/advisories/GHSA-63cw-57p8-fm3p)
- Hệ thống chưa có liveness detection để chống phát lại ảnh hoặc video. Chưa đo tỷ lệ nhận nhầm, từ chối nhầm hoặc tải song song nhiều trạm. Một tiến trình chỉ xử lý một lượt suy luận tại một thời điểm và có thể trả `AI_BUSY`.
- Chưa xác minh đầy đủ luồng 20 ảnh, cách ly đơn vị, thay thế phiên và restore trên Railway. Chưa đo cold start hay thời gian AI đầu cuối qua Internet. SQLite Cloud tạm thời và bản nháp trong RAM có thể mất khi tiến trình dừng.
- Các phép thử Ngrok và Quick Tunnel xác nhận chính sách tại origin mô phỏng. Kiểm thử webcam vật lý trên desktop và qua hai mạng độc lập vẫn nằm ngoài bằng chứng tự động.
