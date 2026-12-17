# FaceTrack AI · Báo cáo tích hợp và chuẩn bị demo DA1

Ngày 18/12/2026 · Nhánh feature/automatic-face-attendance · Baseline 92efa9e

**Ứng viên demo local sau kiểm tra webcam tại chỗ.** Chưa xác nhận sẵn sàng cho demo từ xa hoặc đưa nhánh này lên GitHub.

## 1. Tổng quan và đối chiếu các task

Task 1 xác lập kiến trúc, sao lưu và 85 test baseline. Task 2 thêm đăng ký tự động từ 20 ảnh. Task 3 thêm trạm tự quét theo lớp, xác nhận mặc định ba khung và fallback thủ công. Task 3.1 tối ưu thu mẫu theo nhóm, khôi phục tiếng Việt và bảo toàn giờ đầu bằng ghi có điều kiện. Task 3.2 thay kiểm tra ảnh gần giống bằng kiểm tra trùng pixel, giới hạn hàng đợi và thống nhất tiến độ theo accepted_count. Đã đối chiếu các yêu cầu bảo toàn cho Task 4. Không tìm thấy báo cáo triển khai hay benchmark riêng của Task 4 trong tài liệu và lịch sử cục bộ được cung cấp.

## 2. Kiến trúc và luồng hiện hành

- Trình duyệt dùng Jinja, Bootstrap, JavaScript và webcam. Flask kiểm tra quyền và phiên trong DB. Waitress phục vụ loopback, SQLite dùng WAL và ngrok chuyển tiếp HTTPS trong chế độ từ xa. Dark Mode và ứng dụng desktop giữ nguyên.
- Quản lý nhập họ tên, MSSV, lớp, xác nhận đồng ý và bấm **Bắt đầu đăng ký**. Trình duyệt thu khoảng 4 FPS khi điều kiện cho phép, tối đa bốn ảnh chờ và bốn ảnh trong một request. Backend xác nhận tiến độ, tự lưu hồ sơ cùng embedding khi đủ 20 ảnh hợp lệ. **Hoàn tất** xuất hiện sau xác nhận lưu và đưa biểu mẫu về trạng thái ban đầu. Ảnh nguồn không được lưu.
- Quản lý chọn lớp, mở trạm và cấp quyền camera một lần. Trạm gửi từng ảnh. Backend xác nhận mặc định ba ảnh hợp lệ cùng danh tính và revision trong tổ chức, lớp và buổi. Kết quả hiện họ tên, MSSV, giờ ghi và có âm thanh khi ghi mới nếu trình duyệt cho phép. Hết cooldown, trạm trở về chờ. Có thể tắt tự động để quét thủ công. Camera dừng khi trạm đóng hoặc rời trang.
- MTCNN phát hiện đúng một mặt và landmarks. Kiểm tra confidence lớn hơn 0,90, kích thước/vị trí mặt, tư thế, độ sáng và độ nét. Đăng ký loại ảnh trùng pixel và kiểm tra tính nhất quán danh tính. InceptionResnetV1 dùng checkpoint VGGFace2 xác minh SHA-256, tạo embedding 512 chiều. Đối sánh cosine giữ ngưỡng 0,60 và từ chối kết quả mơ hồ.
- Một bản ghi hợp lệ cho mỗi tổ chức, ngày theo giờ Việt Nam và sinh viên. Trạm lọc gallery theo lớp đã chọn. SQLite có khóa duy nhất và thao tác ghi có điều kiện marked_at IS NULL trong giao dịch. Lịch sử và thống kê dùng mốc đầu cùng giờ quy định của buổi. Giờ ghi lưu UTC. Hệ thống chưa có nhiều ca độc lập cho cùng sinh viên trong một ngày.

## 3. Kiểm thử chức năng và toàn vẹn

| Nhóm | Kịch bản đã kiểm tra bằng test |
| --- | --- |
| Tài khoản và quyền | Đăng nhập đúng/sai, đăng xuất có CSRF, phiên bị thay, đăng nhập song song, tạo đơn vị/cấp quản lý, kiểm tra vai trò và cô lập tổ chức. |
| Hồ sơ sinh viên | Tạo, sửa, trùng MSSV, vô hiệu hóa, xóa mềm, khôi phục, xóa vĩnh viễn có xác thực lại và gỡ định danh theo quy tắc. |
| Đăng ký tự động | 20 ảnh chính diện khác pixel, trùng ảnh, ảnh lỗi, không lẫn danh tính, hủy, hết lượt thử, gửi lại nhóm cuối, rollback lỗi SQLite và đăng ký liên tiếp. |
| Trạm điểm danh | Người chưa đăng ký, lớp/tổ chức khác, nhiều mặt, xác nhận chưa ổn định, phiên hoặc buổi đóng giữa suy luận, quét lại và fallback thủ công. |
| Giờ và báo cáo | 07:55 giữ nguyên sau 08:15, muộn từ lần đầu, quét lặp, trạm song song trên SQLite độc lập, ngày mới, lịch sử, thống kê và Excel theo phạm vi. |
| Test tích hợp Task 5 | Dùng mẫu vừa đăng ký tự động để ghi điểm danh lúc 07:55, sau đó quét thủ công lúc 08:15 và đối chiếu mốc đầu. |

Baseline 102 PASS, 0 FAIL, 0 SKIP. Suite cuối 103 PASS, 0 FAIL, 0 SKIP trong 80,444 giây, với SQLite riêng và khóa giả. Lần chạy đầu của test tích hợp mới thất bại vì fixture thủ công gửi byte thô thay cho ảnh. Sửa fixture bằng PNG tổng hợp, rồi chạy lại toàn bộ suite. Không phát hiện lỗi runtime có thể tái hiện cần sửa trong Task 5.

SQLite trắng trong bản sao nâng cấp tới b2406e21c39a. Kiểm tra schema không phát hiện migration thiếu. Tạo Super Admin thử nghiệm qua CLI thành công. Kiểm tra toàn vẹn và khóa ngoại thành công. Python 3.11.9, 16/16 bản thư viện khớp manifest và pip check không báo lỗi. Bộ test dùng khóa giả và database riêng. DB đang vận hành không bị sửa.

## 4. Hiệu năng và phương pháp đo

| Chỉ số | Số đo và phạm vi |
| --- | --- |
| Mục tiêu | Thu 20 ảnh hợp lệ trong khoảng 5 giây nếu chất lượng ảnh và tốc độ xử lý đáp ứng. |
| Khởi tạo camera vật lý | Chưa đo. MediaDevices và nguồn khung được mô phỏng khi kiểm tra JavaScript. |
| Thu và tổng thời gian đăng ký | Mô phỏng phản hồi 45 ms. Thu 20/20 trong 4,76 giây, tổng 4,83 giây, sáu request gửi khung. Với phản hồi 1 giây, một ảnh bị loại và một lần mất phản hồi cuối, thu 21 ảnh trong 6,01 giây, tổng 9,03 giây, tối đa tám ảnh chờ/đang xử lý. |
| Phát hiện và chất lượng | Checkpoint thật chạy CPU, nhóm bốn PNG trống 640×480. Lần lạnh 3.540,9 ms, gồm nạp model 3.386,3 ms. Trung vị kiểm tra bốn ảnh khi nóng 140,6 ms qua bảy lượt. Tất cả trả NO_FACE. |
| Embedding | Checkpoint thật, trung vị 216,1 ms cho bốn crop tổng hợp. |
| Đối sánh | Trung vị 4,35 ms trên 100 vector tổng hợp. Đầu vào embedding đã có sẵn nên số này không gồm giải mã, phát hiện hoặc tạo embedding. |
| Ghi SQLite | 11,7 ms cho một lần lưu hồ sơ trong fixture tự động. |
| HTTP điểm danh | Waitress loopback, AI giả lập, chín request mỗi chế độ. Trung vị Local 19,4 ms và origin cấu hình kiểu Ngrok 19,8 ms. Chưa đo end-to-end qua camera, ba khung thật và mạng ngoài. |
| CPU/GPU/RAM | Tiến trình benchmark dùng trung bình tương đương 1,81 lõi logic trong đoạn đo, máy báo 20 lõi logic. Working set cuối 571,2 MiB, đỉnh 572,5 MiB. PyTorch 2.6.0+cpu, CUDA không khả dụng. GPU không tham gia phép đo. |
| Băng thông | Tổng payload bốn PNG trống là 7.836 byte trước overhead HTTP. Chưa đo throughput hoặc kích thước JPEG từ camera thật qua tunnel. |

Các số đo trên là kết quả Task 5, không phải đo trên sinh viên thật. Mô phỏng Task 3.2 trước đó cho 4,92 giây thu nhanh và 5,94 giây thu chậm. Task 5 không sửa pipeline hay ngưỡng sau khi đối chiếu hành vi. Chưa có tập dữ liệu để báo cáo độ chính xác hoặc số đo tải đồng thời trên thiết bị demo.

## 5. Bảo mật và điều kiện phát hành

- Kiểm thử tự động xác minh quyền, cô lập tổ chức, thay phiên, CSRF, giới hạn upload và rate limiting. Đường xử lý được rà soát sử dụng RAM cho ảnh và dấu vân tay khung tạm thời. Không thấy mã ghi ảnh hoặc embedding vào log. Không kiểm tra log dữ liệu vận hành hoặc thực hiện kiểm thử xâm nhập.
- Rà Git, .gitignore, .env.example, cây thư mục và lịch sử. Không phát hiện mẫu khóa thật phổ biến hoặc file DB, ảnh khuôn mặt, embedding trong bốn cây commit được rà. Đây là rà theo mẫu, không bảo đảm phát hiện mọi dữ liệu nhạy cảm.
- **Chặn phát hành GitHub:** hostname ngrok vận hành có trong facetrack/tunnel.py và docs/DEPLOYMENT_GUIDE.md ở a59e4b7, 0bd1914 và 92efa9e. Báo cáo không chép lại hostname. Xóa chuỗi khỏi một commit mới không loại nó khỏi lịch sử. Cần phê duyệt cấu hình riêng cho máy demo và một lịch sử phát hành sạch trước khi merge/push. Giữ nguyên cấu hình vận hành và nhánh hiện tại trong Task 5.
- Ảnh in và video phát lại có thể đánh lừa nhận diện. Kiểm tra chất lượng và nhiều khung không phải liveness. Demo có người giám sát và sự đồng ý. Dùng Local khi dữ liệu không được phép đi qua trung gian. Nếu demo qua ngrok, xác minh Full Capture tắt. Không thêm mô hình AI.

## 6. Cài đặt, launcher và kịch bản demo

| Kiểm tra | Kết quả |
| --- | --- |
| START_LOCAL.bat | Bản sao từ commit từ chối chiếm 8081 đang bận. Test Waitress dùng loopback với cổng tạm. Chưa thực hiện khởi động mới hoặc mở trình duyệt bằng wrapper trong Task 5. |
| STOP.bat | Bản sao không tiếp quản tiến trình ngoài nó. Sau lệnh STOP, PID đang phục vụ 8081 giữ nguyên. |
| START.bat | Bản sao dừng đúng ở kiểm tra thiếu .venv-web. Đã thử quy tắc origin, cookie Secure và CSRF kiểu Ngrok. Chưa mở tunnel công cộng. |
| INSTALL.bat | Chạy từ bản sao, từ chối an toàn vì 8081 đang dùng. Chưa tải lại dependency trong một môi trường mới. Migration và tạo chủ hệ thống đã kiểm tra riêng bằng interpreter web. |
| Thiết bị và trình duyệt thật | Chưa kiểm tra mở trình duyệt tự động, điện thoại, webcam vật lý, âm thanh thật hoặc mất Internet qua tunnel. Mô phỏng JavaScript đã kiểm tra mất kết nối, hủy, reset, dừng camera và quay lại chờ. |

1. Trên máy Windows sạch, cài Python 3.11 x64 kèm launcher py, chạy INSTALL.bat khi cổng trống, tạo Super Admin qua prompt ẩn rồi chuẩn bị checkpoint theo [README](../README.md). Không chép SQLite thật sang máy thử.
2. Chạy START_LOCAL.bat. Tạo hai đơn vị thử để kiểm tra phạm vi quyền. Với sinh viên đã đồng ý, nhập thông tin, bấm **Bắt đầu đăng ký**, nhìn thẳng và đối chiếu tiến độ 20/20. Sau **Hoàn tất**, thử sinh viên kế tiếp và một lượt hủy.
3. Chọn lớp và mở trạm, cấp quyền camera. Kiểm tra nhận diện không cần nút, giờ ghi, âm thanh nếu có và người tiếp theo. Quét lại sau mốc đi muộn, đối chiếu lịch sử, thống kê và Excel. Tắt tự động để thử quét thủ công rồi đóng trạm và xác nhận camera dừng.
4. Nếu demo từ thiết bị khác, dùng START.bat với cấu hình hiện hành. Thử HTTPS, camera, đăng nhập và phục hồi khi ngắt mạng trên thiết bị đó. Kiểm tra STOP.bat chỉ dừng tiến trình do launcher quản lý.

## 7. File thay đổi và bước Git

- tests/test_automatic_enrollment.py thêm test tích hợp từ đăng ký tới ghi tự động và quét lại thủ công.
- docs/AUTOMATION_FINAL_REPORT.md ghi kết quả tích hợp, đo kiểm, điều kiện demo và chặn phát hành.
- README.md và docs/TEST_REPORT.md trỏ đến báo cáo Task 5.

Task 5 không thay runtime, schema, launcher, giao diện, domain hoặc ngưỡng AI. Chưa commit, merge, push hay tạo GitHub Release. Kiểm tra git status, git diff và git diff --cached. Khi được xác nhận, stage theo danh sách file và làm commit cục bộ. Chỉ merge/push lịch sử phát hành sạch sau khi xử lý hostname và kiểm tra nhánh đích, remote và quyền GitHub. Xác thực bằng trình duyệt qua Git Credential Manager nếu cần.

