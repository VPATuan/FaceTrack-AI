# Yêu cầu FaceTrack AI

## Phạm vi

FaceTrack AI là website chấm công cho một đơn vị, triển khai tập trung và dùng từ nhiều trình duyệt qua Internet. Mỗi người có tài khoản riêng. Đồ án gồm năm trang và một ca ban ngày cho mỗi ngày làm việc. Chương trình desktop DA1 vẫn có điểm vào riêng. Báo cáo hiện trạng nằm trong [CODEBASE_ANALYSIS.md](docs/CODEBASE_ANALYSIS.md).

Triển khai demo trên máy Windows cá nhân. Waitress phục vụ frontend, backend và AI từ cùng origin, với SQLite/SQLAlchemy lưu dữ liệu trên máy. Cloudflare Quick Tunnel cấp URL HTTPS tạm thời cho trình duyệt ở mạng khác. Người dùng chỉ cần trình duyệt, tài khoản và webcam nếu chấm công. Máy chủ, mạng và Tunnel phải hoạt động trong buổi demo. Phạm vi đồ án không yêu cầu thuê hosting, mua tên miền hoặc vận hành 24/7.

## Yêu cầu chức năng

| ID | Yêu cầu | Kết quả quan sát được |
| --- | --- | --- |
| FR-01 | Tài khoản độc lập, truy cập Internet và đồng thời | Hai tài khoản có thể hoạt động cùng lúc trên các máy khác nhau. Mọi thiết bị đọc cùng cơ sở dữ liệu. |
| FR-02 | Phân quyền Admin và Employee | Employee xem và chấm công cho chính mình. Admin quản lý nhân viên, dữ liệu đăng ký, cấu hình và báo cáo. Backend kiểm tra quyền ở từng thao tác. |
| FR-03 | Mỗi tài khoản có một phiên hợp lệ | Khi lần đăng nhập mới được commit, cookie cũ không truy cập được tài nguyên bảo vệ. Trang cũ chuyển về Login khi polling nhận 401. |
| FR-04 | Camera và xác minh 1:1 | Trình duyệt xin quyền camera, chụp ảnh theo thao tác người dùng. Server yêu cầu đúng một mặt hợp lệ và đối chiếu với mẫu của tài khoản hiện tại. |
| FR-05 | Check-in và Check-out | Server ghi thời gian UTC, xác định ngày công theo `Asia/Ho_Chi_Minh` và chỉ ghi sau khi xác minh đạt. Check-out cần một Check-in cùng ngày. |
| FR-06 | Chống trùng và an toàn khi thử lại | Mỗi nhân viên chỉ có một cặp Check-in/Check-out mỗi ngày công. Gửi lại cùng khóa của thao tác thành công trả kết quả trước đó. |
| FR-07 | Trạng thái ngày công | Hiển thị đúng giờ, đi muộn, về sớm, vắng mặt và thiếu Check-out. Một ngày có thể vừa đi muộn vừa về sớm. Ngày nghỉ, tương lai và ca đang mở có trạng thái riêng. |
| FR-08 | Thống kê nhất quán | Dashboard và báo cáo dùng chung quy tắc tính ngày công. Số ngày đúng giờ, đi muộn, về sớm, thiếu Check-out và làm việc đầy đủ được đếm theo từng trạng thái. Chuyên cần là số ca đã kết thúc có Check-in chia cho số ca theo lịch đã kết thúc. |
| FR-09 | Lịch sử và lịch trực quan | Lọc theo ngày, tháng hoặc năm. Lịch tháng có chú giải và có thể mở chi tiết từng ngày, gồm cả ngày vắng. |
| FR-10 | Quản trị | Admin tạo, cập nhật, khóa tài khoản, cấp lại mật khẩu, quản lý hồ sơ, đăng ký lại hoặc thu hồi mẫu mặt, cấu hình lịch và giờ làm theo ngày hiệu lực. |
| FR-11 | Xuất Excel | Employee xuất lịch sử của mình. Admin xuất toàn đơn vị hoặc nhân viên được chọn. Tệp XLSX dùng cùng phạm vi và kỳ với History, không kèm ảnh hoặc embedding. |

Admin và Employee là hai vai trò riêng trong MVP. Tài khoản Admin chỉ quản trị và tài khoản Employee dùng để chấm công. Phần đăng ký mẫu nằm trong Administration và do Admin thực hiện khi nhân viên có mặt tại thiết bị chụp.

## Năm trang

| Trang | Hiển thị và hành động |
| --- | --- |
| Login | Nhập tên đăng nhập và mật khẩu. Hiển thị lỗi chung khi thông tin không hợp lệ và thông báo khi phiên đã hết hiệu lực. |
| Dashboard | Employee xem thống kê của mình, Admin xem tổng hợp. Có bộ lọc kỳ, thẻ số liệu và biểu đồ Chart.js. |
| Attendance | Employee xem giờ ca và trạng thái hôm nay, mở camera, chọn Check-in hoặc Check-out, xem kết quả và thời gian do server ghi. |
| History | Employee xem lịch và nhật ký cá nhân. Admin lọc theo nhân viên hoặc xem danh sách của đơn vị. |
| Administration | Admin quản lý tài khoản, hồ sơ, mẫu khuôn mặt, giờ làm và ngày nghỉ ngoại lệ. |

## Quy tắc nghiệp vụ đề xuất

- Cấu hình mặc định là thứ Hai đến thứ Sáu, 08:00–17:00, nghỉ trưa 12:00–13:00. Dung sai đi muộn và về sớm đều bằng 0 phút. Admin chỉnh lịch theo ngày hiệu lực ở Task 08.
- Check-in từ 00:00 đến trước giờ kết thúc ca trong ngày công. Check-out sau Check-in và trước 00:00 của ngày kế tiếp. MVP không cho chấm vào ngày nghỉ.
- Check-in sau giờ bắt đầu cộng dung sai là đi muộn. Check-out trước giờ kết thúc trừ dung sai là về sớm. Dấu bằng tại ngưỡng được tính hợp lệ. Đúng giờ nghĩa là có Check-in và không đi muộn. Ngày làm việc đầy đủ có cả hai mốc, đến đúng giờ và không về sớm.
- Ngày công đã đến cuối ca mà không có Check-in là vắng. Đã Check-in nhưng chưa Check-out thì hiển thị đang làm cho đến hết ngày địa phương, sau đó là thiếu Check-out. Ngày tương lai và ngày nghỉ không tính vắng.
- Thời gian thực tế là `check_out_utc - check_in_utc` trừ phần giao với khoảng nghỉ trưa. Ngày thiếu Check-out không có thời lượng. Hiển thị số phút đi muộn/về sớm làm tròn lên từ số giây dương, số phút làm việc thực tế làm tròn xuống. Các kỳ báo cáo tính theo ngày công địa phương, giới hạn trong thời gian làm việc của nhân viên.

## Yêu cầu phi chức năng

| ID | Yêu cầu và cách kiểm tra |
| --- | --- |
| NFR-01 | Hash mật khẩu bằng Werkzeug. Secret lấy từ môi trường. Không mở debug trong triển khai, dùng HTTPS và cookie `Secure`, `HttpOnly`, `SameSite=Lax`. |
| NFR-02 | CSRF cho login, logout và mọi thao tác ghi. Kiểm tra vai trò, chủ sở hữu, trạng thái phiên và tài khoản tại backend. Từ chối request vượt giới hạn kích thước và tần suất. |
| NFR-03 | Ảnh chấm công xử lý trong RAM. Mẫu sinh trắc học lưu riêng tư, hạn chế quyền truy cập, có thu hồi và thay thế. Git loại dữ liệu khuôn mặt, database thật, `.env` và bản sao lưu. |
| NFR-04 | Đo trên máy triển khai demo với 10 phiên hoạt động, trong đó tối đa 2 yêu cầu AI đồng thời. Mục tiêu đề xuất là p95 dưới 1 giây cho luồng đọc phổ biến và dưới 5 giây cho chấm công lúc hệ thống đã nạp mô hình. Báo cấu hình máy, tỷ lệ lỗi và số liệu thực tế. |
| NFR-05 | Phiên cũ mất quyền ngay khi phiên mới được commit. Tab đang hiển thị kiểm tra mỗi 5 giây khi có mạng, chuyển trang nếu nhận 401 và kiểm tra lại khi trở về tab. |
| NFR-06 | Dùng migration SQLAlchemy/Alembic với SQLite local. Kiểm thử giao dịch đồng thời bằng kết nối độc lập trên SQLite thật. Web có môi trường riêng và giữ cách chạy desktop hiện tại. |
| NFR-07 | Ghi log kỹ thuật và nhật ký quản trị tối thiểu, không lưu mật khẩu, cookie, ảnh, vector hoặc nội dung request nhạy cảm. Kiểm thử phục hồi từ bản sao lưu riêng tư. |
| NFR-08 | Trạng thái có nhãn chữ, form dùng được bằng bàn phím và có bố cục phù hợp laptop, điện thoại. Camera báo lỗi quyền rõ ràng. |
| NFR-09 | Frontend dùng URL tương đối cùng origin. Waitress nghe loopback, launcher tắt debug, Tunnel chỉ nhận HTTPS cho hostname đã được cấp. Origin có giới hạn kích thước request, database, embedding và ảnh nằm ngoài static. |

MVP chưa có Liveness Detection đáng tin cậy. Đối chiếu khuôn mặt tĩnh có thể sai khi camera nhận ảnh, video hoặc nguồn hình đã ghi. Hệ thống phù hợp demo có giám sát. Chốt chính sách dữ liệu và phương án kiểm chứng người thật trước khi dùng làm căn cứ chấm công chính thức.
## Task 13 · Phạm vi hiện hành

- FaceTrack AI mặc định phục vụ điểm danh sinh viên tập trung. Chỉ tài khoản quản lý được cấp trước có thể đăng nhập và mỗi tài khoản chỉ có một phiên hợp lệ. Hồ sơ sinh viên gồm MSSV, họ tên, lớp, ngày đăng ký và trạng thái, tách khỏi User. Không có đăng ký công khai.
- Admin xác nhận sự đồng ý, chụp ba mẫu bằng camera trình duyệt, quản lý mẫu và có thể vô hiệu hóa hồ sơ. Màn hình dùng chung nhận diện 1:N rồi ghi một lần trong ngày, theo giờ server tại Việt Nam. Khi bật chế độ dùng chung, server khóa chức năng quản trị đến khi xác thực lại mật khẩu.
- Quản lý xem báo cáo theo sinh viên, lớp, ngày hoặc tháng và xuất Excel. Chỉ tính vắng sau giờ đóng đối với danh sách của ngày đã mở. Dữ liệu chấm công nhân viên trước đây được giữ nguyên. Các mục mô tả Employee Portal hoặc ghép nối Kiosk bên dưới phản ánh chế độ cũ.
## Task 14 · Quản lý tài khoản và đơn vị

- Super Admin là chủ hệ thống và dùng màn hình Quản lý tài khoản để tạo đơn vị, cấp Admin, đổi thông tin, đặt lại mật khẩu, khóa/mở khóa và thu hồi phiên. Admin cấp dưới chỉ quản lý một đơn vị. Sinh viên tiếp tục dùng camera và không có tài khoản.
- MSSV chỉ cần duy nhất trong đơn vị. Hồ sơ, dữ liệu khuôn mặt, nhận diện, cài đặt, điểm danh, thống kê và Excel nằm trong đơn vị đang được backend xác nhận. Không có đăng ký công khai. Super Admin chọn đơn vị trong phiên.
- Mỗi tài khoản vẫn có tối đa một phiên hợp lệ. Khóa, đặt lại mật khẩu, đổi username hoặc chuyển đơn vị sẽ thu hồi phiên của tài khoản đó. Giao diện không hỗ trợ tạo, xóa, khóa hoặc hạ quyền Super Admin.
## Task 14.2 · Xóa và khôi phục sinh viên

Admin quản lý Thùng rác trong đơn vị của phiên. Xóa mềm giữ hồ sơ, mẫu và lịch sử, đồng thời loại sinh viên khỏi danh sách thông thường và nhận diện 1:N. Khôi phục giữ trạng thái hoạt động cũ, sử dụng lại mẫu và kiểm tra MSSV đang dùng. Xóa vĩnh viễn chỉ thực hiện từ Thùng rác với MSSV và mật khẩu xác nhận. Lịch sử giữ số liệu cùng lớp, ngày và giờ, sau khi gỡ liên kết hồ sơ, họ tên và MSSV.
