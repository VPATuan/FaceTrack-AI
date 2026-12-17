# Kiểm thử webcam và xác minh khuôn mặt

## Chuẩn bị

1. Chạy web theo [hướng dẫn PyCharm](PYCHARM_SETUP.md). Cài hai manifest trong `.venv-web`. Checkpoint cần có là `instance/torch/checkpoints/20180402-114759-vggface2.pt` hoặc tệp do `FACE_CHECKPOINT` trỏ đến. Bản SHA-256 được ứng dụng chấp nhận là `281cebca8662831adb987a874bdcb36e73f5b1c6dc5ee5878f305e985625d99b`. Model được nạp khi có yêu cầu đầu tiên. [Bản phát hành facenet-pytorch](https://github.com/timesler/facenet-pytorch/releases/tag/v2.2.9)
2. Mở `http://127.0.0.1:5000` trên chính máy chạy web. Camera qua trình duyệt cần localhost hoặc HTTPS. Tắt luồng desktop nếu ứng dụng desktop đang dùng cùng webcam. [MDN getUserMedia](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia)
3. Đăng nhập Admin. Trong **Quản trị**, tạo hoặc chọn một nhân viên có mặt và đã đồng ý sử dụng mẫu. Mở **Quản lý mẫu khuôn mặt**, cấp quyền camera, chụp 3 ảnh ở các góc nhẹ khác nhau và bấm **Lưu mẫu**. Admin có thể dùng **Thu hồi mẫu hiện tại** để xóa mẫu đang hoạt động.

## Luồng xác minh

1. Đăng nhập Employee đó bằng cửa sổ riêng hoặc hồ sơ trình duyệt khác. Nếu là tài khoản mới, đổi mật khẩu tạm rồi đăng nhập lại. Mở **Chấm công**, đối chiếu tên, mã nhân viên và đồng hồ giờ Việt Nam.
2. Bấm **Mở camera**, cấp quyền và đứng một mình trong khung hình, ánh sáng đều. Trong ngày làm việc trước 17:00, bấm **Check-in**. Sau khi đã Check-in, bấm **Check-out** để chụp một ảnh mới. Kiểm tra điểm cosine, mốc giờ Việt Nam và trạng thái. Mỗi thao tác chỉ ghi một lần. Điểm từ 0,60 trở lên được tính là khớp.
3. Thử để khung hình trống và thử có hai người cùng xuất hiện. Chờ thông báo không có mặt hoặc nhiều mặt. Với người tham gia khác đã đồng ý, thử xác minh trên tài khoản ban đầu để kiểm tra trường hợp không khớp.
4. Tải lại trang Chấm công và mở **Lịch sử** để đối chiếu mốc đã lưu. Ca mặc định 08:00–17:00, thứ Hai đến thứ Sáu, nghỉ trưa 12:00–13:00. Dùng tài khoản thử đã đăng ký mẫu để tránh ghi nhầm vào hồ sơ sử dụng thực tế. Kiểm thử tự động mô phỏng các mốc giờ mà không đổi giờ máy Windows.
5. Từ chối quyền camera và thử thiết bị không có camera để kiểm tra thông báo tương ứng. Rời trang hoặc bấm **Tắt camera**, kiểm tra đèn/biểu tượng camera tắt. Đăng nhập cùng Employee ở trình duyệt khác để kiểm tra camera dừng khi phiên cũ hết hiệu lực.

Chưa có Liveness Detection. Ảnh, video phát lại hoặc camera ảo có thể đánh lừa hệ thống. Điểm cosine chỉ biểu thị độ tương đồng. Để đánh giá ngưỡng, dùng phiên chụp khác với phiên đăng ký, thử nhiều góc và điều kiện sáng, ghi số lần chấp nhận nhầm và từ chối nhầm. Kiểm thử tự động với ảnh tổng hợp chỉ xác minh hợp đồng API và biên ngưỡng.

## Tận dụng ảnh đã có từ ứng dụng desktop

Chỉ dùng khi đã đối chiếu thủ công toàn bộ thư mục ảnh với đúng nhân viên và có quyền sử dụng. Lệnh hỏi xác nhận, đọc ảnh đã cắt trong thư mục cục bộ và thay mẫu web bằng embedding trung bình chuẩn hóa. Thư mục gốc giữ nguyên.

```powershell
& .\.venv-web\Scripts\python.exe -B -m flask --app wsgi import-desktop-face --employee-code MA_NV --directory "TEN_THU_MUC_CHINH_XAC" --admin-username TEN_ADMIN
```

Lệnh yêu cầu từ 3 đến 100 ảnh JPEG/PNG. Nếu chưa thể xác nhận ánh xạ hoặc chất lượng ảnh cũ, đăng ký lại bằng webcam. Ảnh gửi từ web được xử lý trong RAM và database chỉ lưu mẫu đại diện cùng metadata.

## Kiểm thử backend

```powershell
& .\.venv-web\Scripts\python.exe -B -m unittest discover -s tests -v
```
