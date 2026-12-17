# Kế hoạch kiểm thử FaceTrack AI

## Phương pháp và môi trường

- Unit test xác minh quy tắc ngày công, múi giờ, kiểm tra đầu vào và phép so sánh vector. Integration test dùng Flask test client, URL DB test, CSRF thực và đồng hồ server kiểm soát được. Fake AI cho các kịch bản nghiệp vụ và cạnh tranh.
- Chạy migration và test trên SQLite tệp tạm với foreign keys bật. Test cạnh tranh dùng kết nối độc lập và điểm đồng bộ giữa request. Kiểm tra WAL trước khi chạy Waitress, giữ nguyên ràng buộc chống ghi trùng và kiểm tra thời gian chờ khi database bận.
- Task 05.1 dùng HTTP loopback với các header dự kiến của Cloudflare để kiểm thử origin Waitress. Task 11 dùng hai thiết bị ở hai mạng truy cập cùng URL HTTPS Quick Tunnel. Dùng ảnh tổng hợp để tự động hóa. Mẫu thật chỉ dùng trong bài đánh giá AI được phép và có giám sát.

## Ma trận kiểm thử

| ID | Kịch bản | Tiêu chí đạt |
| --- | --- | --- |
| T01 · FR-01/02 | Hai tài khoản đang hoạt động ở hai trình duyệt, Employee thử truy cập API Admin và xem dữ liệu người khác. | Phiên độc lập. Mọi truy cập trái quyền bị từ chối, kể cả sửa URL hay tham số ID. Dữ liệu chính xác sau reload từ thiết bị khác. |
| T02 · FR-03 | Đăng nhập cùng tài khoản A rồi B. Gọi ngay API bảo vệ bằng A, giữ A mở để polling. Thử logout A sau khi B đã đăng nhập. | A nhận 401 sau commit B, tab đang mở chuyển Login tại poll kế tiếp. B vẫn hợp lệ sau logout A. |
| T03 · FR-03 | Hai login đồng thời, phiên hết hạn, sửa cookie, đổi mật khẩu, đổi vai trò hoặc khóa tài khoản. | Chỉ token của lần commit sau cùng hợp lệ. Phiên bị sửa/hết hạn/thu hồi không gọi được tài nguyên bảo vệ. Tài khoản cần đổi mật khẩu không vào được chức năng khác. |
| T04 · FR-03/05 | Dừng request chấm công ngay sau khi AI đạt. Login mới hoặc thu hồi mẫu ở browser khác, rồi cho request cũ tiếp tục. Thử đổi lịch tại biên ngày bằng đồng hồ giả. | Request có phiên hoặc mẫu cũ không ghi công. Lịch và ngày công được kiểm tra lại tại giao dịch ghi. |
| T05 · FR-04 | Cho phép và từ chối camera, không có webcam, mất mạng, tab ẩn rồi quay lại, dừng camera và rời trang. | Preview và lỗi đúng theo trạng thái. Dừng track khi cần. Lỗi mạng không bị xem là 401, quay lại tab sẽ kiểm tra phiên ngay. |
| T06 · FR-04/10 | Đăng ký mẫu đủ 3 ảnh, thử ảnh hỏng, quá giới hạn, sai định dạng, không mặt hoặc nhiều mặt, vector lỗi, mẫu khác phiên bản. | Chỉ đăng ký hợp lệ mới thay mẫu. Thu hồi mẫu thì không xác minh được. Ảnh/video chấm công không xuất hiện trong static, DB, log hoặc thư mục upload. |
| T07 · FR-04 | Ảnh mẫu và truy vấn cùng pipeline màu với ảnh tổng hợp có kênh RGB phân biệt. Giả lập mẫu khớp, không khớp và tài khoản khác. | Adapter dùng BGR nhất quán. Backend chỉ so với mẫu của người đăng nhập. Điểm bằng ngưỡng được chấp nhận, điểm dưới ngưỡng bị từ chối. |
| T08 · FR-05/06 | Check-out trước Check-in. Thử ghi hai lần cùng khóa, cùng khóa khác hành động, khóa khác cùng hành động, retry qua nửa đêm và giả giờ client. | Check-out thiếu Check-in bị từ chối. Cùng khóa và hành động trả mốc cũ. Xung đột trả 409. Giờ client không tác động ngày công. |
| T09 · FR-06 | Gửi hai Check-in đồng thời và hai Check-out đồng thời bằng kết nối riêng, thử cả cùng khóa và khóa khác. Tiêm lỗi sau khi cập nhật ngày công nhưng trước khi ghi biên nhận. | Chỉ có một mốc mỗi loại, phản hồi đúng 201/200/409 theo hợp đồng. Lỗi giữa giao dịch rollback cả ngày công lẫn biên nhận. |
| T10 · FR-07 | Kiểm tra đúng ngưỡng và lệch một giây cho giờ bắt đầu/kết thúc, dung sai, giờ cuối ca, nửa đêm Việt Nam, ngày nghỉ, ngày tương lai, ngày ngoài thời gian làm việc. | Phân loại đúng giờ/đi muộn/về sớm, cho phép vừa muộn vừa sớm, vắng sau khi đến cuối ca, thiếu Check-out sau nửa đêm. Không đánh dấu vắng cho ngày nghỉ hoặc ngày tương lai. |
| T11 · FR-08/09 | Fixture gồm 5 ngày công đã kết thúc. Thứ Hai 08:00–17:00, thứ Ba 08:30–16:30, thứ Tư chỉ Check-in đúng giờ, thứ Năm vắng, thứ Sáu 08:00–17:30. Ngoài ra có một ngày nghỉ và một ngày tương lai. | 4 ngày Check-in, 2 ngày đầy đủ, 1 ngày đi muộn, 1 ngày vắng, 1 ngày thiếu Check-out, tổng 23 giờ 30 phút sau khi trừ nghỉ trưa. Dashboard, lịch, bảng và bộ lọc kỳ cùng kết quả. |
| T12 · FR-10 | Thêm lịch hiệu lực tương lai, thử sửa lịch quá khứ, trùng mã nhân viên, tạo tài khoản lỗi giữa giao dịch, thu hồi mẫu và kiểm tra audit. | Dữ liệu cũ giữ nguyên. Không có hồ sơ mồ côi. Audit đủ người, hành động và thời gian, không chứa dữ liệu nhạy cảm. |
| T13 · FR-11 | So sánh nội dung Excel với History, thử xuất của Employee, Admin và chuỗi tên bắt đầu bằng dấu công thức. | Employee chỉ tải dữ liệu của mình. Admin tải theo bộ lọc, số liệu khớp, ô tên là văn bản và dữ liệu sinh trắc học không có trong tệp. |
| T14 · NFR-01/02/03 | CSRF thiếu hoặc sai ở login, logout và các mutation. Kiểm tra cookie, secret, DB hash, giới hạn request, HTTPS và truy cập trực tiếp đường dẫn dữ liệu riêng tư. | Request sai bị chặn. HTTPS/cookie đúng cấu hình. Mật khẩu lưu bằng hash, secret không ở repo, dữ liệu riêng tư không tải được qua web. |
| T15 · NFR-04/05 | 10 phiên hoạt động liên tục 5 phút và tối đa 2 yêu cầu AI song song trên hệ thống đã khởi động. Đo p95, tỷ lệ lỗi, 429/503, CPU/RAM và thời gian polling. | Đạt mục tiêu đề xuất trong REQUIREMENTS hoặc ghi rõ chênh lệch và điều chỉnh trước demo. Không ghi trùng hoặc lẫn người khi tải tăng. |
| T16 · NFR-06/07/08 | Migration DB sạch, backup/restore bằng DB giả lập, khởi động khi thiếu checkpoint, thao tác bàn phím và kiểm tra hồi quy desktop. | Phục hồi dữ liệu và thu hồi phiên cũ. Sự cố AI báo rõ, các trang đọc vẫn dùng được. UI có nhãn trạng thái. Desktop giữ điểm vào và import được. |
| T17 · NFR-09 | Mô phỏng origin Waitress với Host hợp lệ, HTTPS, CF-Connecting-IP. Thử Host khác, truy cập HTTP, gửi X-Forwarded-Host/X-Forwarded-For giả và thiếu/đổi Referer. | Chỉ origin HTTPS đã cấu hình được phục vụ. Header ngoài danh sách bị bỏ qua. POST cross-origin bị từ chối và không có CORS cho origin lạ. Cookie phiên có Secure, HttpOnly, SameSite. |
| T18 · Task 11 | Hai máy ở hai mạng mở URL Quick Tunnel, đăng nhập, thử Admin/Employee, polling thay phiên, quyền webcam và URL cho file riêng tư. Dừng Tunnel và kiểm tra lại. | Trình duyệt chỉ gửi API tới cùng host, webcam dùng HTTPS. Cổng Waitress chỉ nghe loopback. Không tải được SQLite, embedding, ảnh, secret hoặc checkpoint. URL ngừng hoạt động khi dừng Tunnel. |

## Đánh giá AI và điều kiện nghiệm thu

- Tách ảnh đăng ký khỏi tập xác minh. Đo lỗi từ chối người đúng và chấp nhận người khác với nhiều ánh sáng, khoảng cách và camera. Ghi số lần thử, phiên bản mô hình/pipeline, ngưỡng và giới hạn bộ mẫu. Thử trình chiếu ảnh/video trong demo có giám sát để minh họa giới hạn của đối sánh tĩnh.
- Chạy các bài T01–T18 theo mốc chức năng. Ghi kết quả, môi trường và lỗi theo ID. Bài dùng Check-in/Check-out thực hiện sau Task 06. Bài Tunnel thực hiện tại Task 11.
## Task 12 · Attendance Kiosk

- Tạo hồ sơ không có tài khoản và đăng ký ba ảnh thử nghiệm. Lưu mẫu cho Kiosk yêu cầu xác nhận đồng ý. Mẫu hiện có vẫn dùng cho luồng Employee 1:1.
- Cấp và dùng mã từ trình duyệt riêng. Kiểm tra mã dùng một lần, CSRF, thiết bị chưa kích hoạt, giới hạn tần suất và thu hồi quyền.
- Dùng ảnh tổng hợp và giả lập tầng mô hình để kiểm tra hai nhân viên, người lạ, nhiều khuôn mặt và nhiều ứng viên vượt ngưỡng. Gửi hai request cạnh tranh qua SQLite tệp với kết nối độc lập. Chỉ một request được ghi.
- Đối chiếu chấm công trên History và Dashboard. Thử camera thật, toàn màn hình và HTTPS qua Quick Tunnel trên thiết bị demo được cấp quyền.


## Task 3 · Trạm tự động

- Kiểm tra đúng lớp/tổ chức, khuôn mặt lạ, nhiều mặt, không có mặt, đổi danh tính, frame lặp và vòng quét thay đổi sau lỗi mạng. Chưa đủ ba frame thì không ghi.
- Chạy hai kết nối SQLite độc lập cùng ghi một sinh viên. Xác minh 201 và 200 có cùng mốc UTC, chỉ một bản ghi được đánh dấu. Thử request song song cùng phiên và buổi đóng giữa suy luận.
- Kiểm tra HTTP qua Waitress loopback ở Local và với các header proxy đáng tin cậy của origin Ngrok. Chỉ dùng fixture tổng hợp. Đo riêng độ trễ HTTP với AI giả lập và suy luận checkpoint thật trên khung trống. Cần kiểm thử webcam thật, tải nhiều trạm và đường truyền HTTPS trong môi trường trình diễn trước khi đánh giá độ chính xác hoặc công bố FPS thực tế.
- Dùng kiểm thử trình duyệt để xác nhận UI phục hồi khi mất mạng/camera, hủy request cũ, dừng camera khi buổi hết hạn, chuyển thủ công và phát âm thanh khi trình duyệt cho phép.


## Task 3.1 · Kiểm thử hồi quy

- Kiểm tra UTF-8 của HTML, JavaScript và thông báo JSON động. Dùng ảnh tổng hợp để thử nhóm hỗn hợp hợp lệ/không hợp lệ, gửi lại nhóm, nhóm quá lớn và hai lượt đăng ký.
- Đo riêng cấp quyền camera, thời gian giữa hai ảnh hợp lệ đầu/cuối, giải mã/chất lượng, suy luận embedding, thời gian ghi và tổng độ trễ. Số đo mô phỏng điều phối, checkpoint thật trên ảnh tổng hợp và webcam thật cần được ghi thành các kết quả riêng.
- Giữ thời gian 07:55 khi nhận diện lại sau mốc 08:00. Kiểm tra cả lần đầu đi muộn, lịch sử, ngày mới, hai trạm và cô lập tổ chức. Trạm cùng ngày dùng chung bản ghi, còn ngày khác tạo bản ghi riêng.
- Với máy demo, kiểm tra hành vi wrapper, chạy Local trên SQLite thử nghiệm, rồi kiểm tra webcam và đường truyền ngrok riêng. Không tải dữ liệu sinh trắc học lên môi trường công khai để thử launcher.


## Task 3.2 · Kiểm thử thu mẫu nhìn thẳng

- Dùng 20 khung tổng hợp có landmarks giống nhau và pixel thay đổi nhẹ. Yêu cầu tiến độ đạt 20 và chỉ tạo một hồ sơ. Thử lại cùng pixel với mức nén PNG khác và xác nhận server loại khung trước MTCNN.
- Kiểm tra giới hạn thử ảnh, số khung chờ, request duy nhất, tiến độ bằng `accepted_count`, lý do từ chối và chỉ báo thành công sau commit. Thử backend chậm, camera không cho khung mới, không có mặt và lỗi chất lượng.
- Kiểm tra batch qua Local và chính sách HTTPS/CSRF của origin Ngrok trong môi trường kiểm thử. Đánh giá riêng webcam thật và tunnel thật trước khi chốt thời gian thu trong buổi demo.
