# Triển khai FaceTrack AI trên Windows

## Kiến trúc và phạm vi

Trình duyệt dùng cùng một origin cho trang web, static files và API. Trong buổi demo, trình duyệt kết nối HTTPS tới Cloudflare. `cloudflared` trên Windows chuyển tiếp yêu cầu đến Waitress qua `127.0.0.1:8080`. Flask, nhận diện AI và SQLite chạy trên máy Windows. Chế độ xem local dùng Waitress HTTP trên `127.0.0.1:8081` và không cấu hình proxy. Không mở cổng router hay chạy dịch vụ lưu trữ trả phí.

Khi người dùng gửi ảnh từ camera, Cloudflare xử lý lưu lượng HTTPS trước khi chuyển ảnh đến máy Windows. Giải thích đường đi này và xin sự đồng ý trước khi gửi ảnh hoặc dùng dữ liệu khuôn mặt thật qua Tunnel. Hệ thống chưa có Liveness Detection. Ảnh hoặc video phát lại có thể qua được đối sánh khuôn mặt.

## Chuẩn bị

- Dùng `.venv-web` và cấu hình `.env` theo [README](../README.md). Giữ nguyên `SECRET_KEY` ngẫu nhiên giữa các lần chạy. Chế độ Tunnel yêu cầu tối thiểu 32 byte. Không chia sẻ `.env`.
- Mặc định SQLite ở `instance/facetrack.sqlite3`. Nếu có `DATABASE_URL`, xác minh đường dẫn trỏ đến SQLite hiện tại. Waitress từ chối khởi chạy khi tệp SQLite không tồn tại. Các script không chạy migration hoặc tạo tài khoản.
- Rà soát [kết quả bảo mật](SECURITY_REVIEW.md) trước khi mở công khai. Bản vá dependency vẫn cần xác minh trong môi trường cô lập và chạy kiểm thử hồi quy.
- Bản Windows x64 có thể đặt tại `instance/tools/cloudflared.exe` hoặc cài bằng `winget install --id Cloudflare.cloudflared --exact` nếu máy có WinGet. Tải bản đúng kiến trúc từ nguồn chính thức và đối chiếu checksum của bản phát hành trước khi chạy. [Tải cloudflared](https://developers.cloudflare.com/tunnel/downloads/) · [GitHub Releases chính thức](https://github.com/cloudflare/cloudflared/releases)

```powershell
& .\instance\tools\cloudflared.exe --version
```

## Khởi động local

Từ thư mục dự án, mở PowerShell và chạy lệnh sau. Giữ terminal mở trong lúc sử dụng.

```powershell
& .\scripts\start_server.ps1
```

Mở [Login local](http://127.0.0.1:8081/login) ngay trên máy chủ. Waitress dùng sáu thread, tối đa 64 kết nối và 7 MiB mỗi request. SQLite chạy WAL. Dịch vụ AI nạp model theo nhu cầu, dùng lại trong tiến trình và khóa truy cập suy luận đồng thời.

## Khởi động và dừng bằng batch

Chạy `INSTALL.bat` trên máy mới đã cài Python 3.11 x64. Script cài thư viện, tạo khóa trong `.env` và chỉ chạy migration tự động khi SQLite mặc định chưa tồn tại. Với database hiện có, script kiểm tra revision và giữ nguyên dữ liệu. Tải checkpoint theo [README](../README.md) để bật nhận diện.

Chạy `START_LOCAL.bat` để mở trang local trên cổng 8081. Để demo qua HTTPS, chuẩn bị tài khoản ngrok, cấu hình Authtoken ngoài repository, dùng đúng hostname trong `facetrack/tunnel.py` và tắt Full Capture. Sau đó chạy `START.bat`. Launcher kiểm tra HTTP tại cổng 8080 với hostname và các header proxy dự kiến, rồi đợi trang đăng nhập trả về HTTP 200 qua HTTPS. `--inspect=false` vẫn được áp dụng cho agent.

Các file trạng thái nằm trong `instance/startup/`. Launcher kiểm tra PID, thời điểm bắt đầu và đường dẫn của tiến trình. Chạy `STOP.bat` để dừng tiến trình do launcher quản lý. Nếu cổng đã có dịch vụ khác, hoặc một agent ngrok chạy bên ngoài launcher, launcher báo lỗi để tránh khởi động trùng. Có thể tiếp tục dùng phiên đã mở thủ công qua URL hiện có.

## Mở HTTPS qua ngrok

Trước khi gửi thông tin đăng nhập hoặc ảnh, vào **Settings → Observability** trong ngrok Dashboard và xác nhận **Full Capture** đang tắt. Cờ `--inspect=false` tắt HTTP inspection cho agent, còn Full Capture là cài đặt riêng ở cấp tài khoản. Nếu có export log, không chọn nội dung request, header hay query chứa dữ liệu nhạy cảm. Dịch vụ ngrok kết thúc TLS ở hạ tầng của mình và chuyển tiếp request đến máy Windows. Chỉ gửi ảnh thật khi người liên quan đã đồng ý. [Tài liệu quyền riêng tư ngrok](https://ngrok.com/docs/gateway/security-dev-productivity/what-data-ngrok-can-see)

1. Dừng connector Cloudflare cũ và tiến trình Waitress dùng cổng 8080 nếu đang chạy. Local Mode trên 8081 có thể chạy song song.
2. Trong PowerShell thứ nhất, chạy origin ngrok.

```powershell
Set-Location D:\DA1
& .\scripts\start_server.ps1 -Mode Ngrok
```

3. Dừng agent ngrok cũ nếu đang chạy. Trong PowerShell thứ hai, dùng alias Windows của bản ngrok đã cài và giữ cả hai terminal mở.

```powershell
& "$env:LOCALAPPDATA\Microsoft\WindowsApps\ngrok.exe" http http://127.0.0.1:8080 --url https://expulsion-booth-vocation.ngrok-free.dev --inspect=false
```

4. Mở [FaceTrack AI qua ngrok](https://expulsion-booth-vocation.ngrok-free.dev/login). Kiểm tra chuyển hướng, cookie và quyền camera qua HTTPS. Khi dừng, nhấn Ctrl+C ở terminal ngrok trước, rồi ở terminal Waitress.

Waitress chỉ nghe loopback. Chế độ ngrok tin đúng hostname trên, tin X-Forwarded-For do một hop loopback chuyển tiếp và dùng phần tử cuối ngrok thêm. Chỉ một giá trị hợp lệ của X-Forwarded-Proto được chấp nhận. X-Forwarded-Host và Forwarded không thay đổi hostname hay scheme. Chế độ HTTPS giữ cookie Secure, CSRF và API cùng origin. [CLI ngrok](https://ngrok.com/docs/gateway/agent/cli) · [Forwarded headers của ngrok](https://ngrok.com/docs/gateway/endpoints/http#upstream-headers)

## Mở HTTPS qua Cloudflare Quick Tunnel dự phòng

1. Sau khi xử lý các điều kiện bảo mật và người quản lý đồng ý mở công khai, chạy `& .\scripts\start_tunnel.ps1` trong terminal thứ nhất. Gõ đúng `MO TUNNEL` khi được hỏi. Script kiểm tra cổng 8080 còn trống rồi trỏ Tunnel vào `http://127.0.0.1:8080`.
2. Sao chép hostname từ URL `https://<hostname>.trycloudflare.com` in trong terminal. Connector có thể đã cấp URL khi origin chưa sẵn sàng.
3. Trong terminal thứ hai, chạy lệnh dưới đây với hostname vừa nhận. Origin chỉ chấp nhận hostname đó, yêu cầu HTTPS từ proxy loopback và cookie Secure. Chỉ chuyển sang bước chia sẻ sau khi mở được trang Login qua URL vừa nhận.

```powershell
& .\scripts\start_server.ps1 -Mode Tunnel -TunnelHost '<hostname>.trycloudflare.com'
```

4. Gửi URL HTTPS đầy đủ cho người tham gia. Dùng tài khoản demo do Admin cấp. Trao đổi mật khẩu qua kênh riêng. Theo dõi cả hai terminal trong lúc demo.

Có thể đặt `$env:FACETRACK_TUNNEL_HOST` trong terminal thứ hai rồi chạy `& .\scripts\start_server.ps1 -Mode Tunnel`. Khi URL đổi, dừng origin Tunnel cũ và khởi động lại với hostname mới. Local HTTP vẫn chạy độc lập trên cổng 8081 với `localhost` và `127.0.0.1`.

## Kiểm thử trên hai máy

Dùng hai máy vật lý và ưu tiên hai mạng khác nhau, chẳng hạn Wi-Fi và hotspot. Ghi thời điểm, hệ điều hành, trình duyệt và kết quả từng bước. Bắt đầu với hai tài khoản Employee riêng và một tài khoản Admin.

| Mục | Thao tác và kết quả mong đợi |
| --- | --- |
| A | Đăng nhập hai tài khoản Employee khác nhau trên hai máy. Cả hai tiếp tục vào Dashboard và chỉ thấy dữ liệu được cấp quyền. |
| B | Đăng nhập cùng một tài khoản trên A rồi B. Request được bảo vệ từ A bị từ chối ngay. Tab A đang mở chuyển về Login ở lần polling kế tiếp, thường khoảng 5 giây. B vẫn dùng được. |
| C | Trên máy từ xa, mở Attendance, cấp quyền camera và thử Check-in/Check-out với người đã đồng ý. Xác nhận khung hình, kết quả và thời gian server. Từ chối quyền camera rồi kiểm tra thông báo. [Kiểm thử webcam](WEBCAM_TEST.md) |
| D | Đăng nhập từ máy khác, mở History và đối chiếu mốc Check-in/Check-out vừa ghi. |
| E | Với Employee, mở Administration và thử chọn nhân viên khác trên History. Backend phải từ chối. |
| F | Với Admin, tạo tài khoản Employee demo. Kiểm tra tài khoản đó đăng nhập được trên máy còn lại. |
| G | Dừng rồi chạy lại Waitress ở terminal thứ hai với cùng hostname. Giữ Tunnel đang chạy. Sau khi origin khôi phục, kiểm tra lại lịch sử đã lưu. |

Khi kiểm tra từ xa, xác nhận trang có HTTPS, static tải đúng, chuyển hướng giữ nguyên origin và camera yêu cầu quyền. Trong DevTools, kiểm tra cookie phiên có Secure, HttpOnly và SameSite=Lax. Request thay đổi dữ liệu thiếu CSRF phải bị từ chối.

## Điểm danh sinh viên

Sao lưu SQLite rồi chạy `& .\.venv-web\Scripts\python.exe -m flask --app wsgi db upgrade` nếu revision chưa ở head. Khởi động Waitress và đăng nhập bằng tài khoản quản lý hiện có. Tạo sinh viên từ **Đăng ký sinh viên**, nhập MSSV, họ tên và lớp. Mở camera, xác nhận đã có sự đồng ý, chụp ba mẫu và lưu.

Vào **Điểm danh → Mở máy điểm danh**. Bật camera. Từng sinh viên đứng trước camera và chọn **Bắt đầu điểm danh**. Để quay lại quản trị, mở **Thoát chế độ điểm danh** và nhập lại mật khẩu quản lý. Không lưu mật khẩu quản lý trong trình duyệt dùng chung. Ngày chưa mở điểm danh không sinh báo cáo vắng mặt.

## Chấm công tại Kiosk cũ

Phần này chỉ áp dụng khi chủ động bật `FACETRACK_LEGACY_EMPLOYEE_MODE=1`.

Sau khi sao lưu SQLite riêng tư và nâng cấp bằng `& .\.venv-web\Scripts\python.exe -m flask --app wsgi db upgrade`, khởi động lại Waitress để nạp mã mới. Dùng cổng local hiện tại hoặc hostname HTTPS đã cấu hình như trên.

1. Trong Admin Portal, vào **Quản trị → Kiosk**. Tạo hồ sơ với họ tên, mã, phòng ban, ngày bắt đầu và liên hệ nếu cần. Nhân viên có tài khoản Portal dùng hồ sơ sẵn có trong **Quản trị → Nhân viên**.
2. Mở **Quản lý khuôn mặt**. Giải thích mục đích sử dụng và xin sự đồng ý của nhân viên trước khi chụp ba mẫu và xác nhận ô đồng ý cho Kiosk. Các mẫu cũ chưa có xác nhận chỉ dùng cho nhận diện 1:1 trên Portal. Thu hồi mẫu sẽ dừng sử dụng mẫu cho cả hai luồng.
3. Trong **Quản trị → Kiosk**, cấp mã cho thiết bị. Trên trình duyệt thiết bị, mở `/kiosk` của cùng origin rồi nhập mã trong vòng 10 phút. Mã chỉ dùng một lần. Quyền trên trình duyệt kéo dài tối đa 30 ngày, có thể thu hồi từ Admin. Cần cấp lại nếu trình duyệt xóa cookie hoặc hostname Quick Tunnel đổi.
4. Bấm **Mở camera** rồi chọn **Check-in** hoặc **Check-out**. Có thể bật toàn màn hình. Đối chiếu bản ghi trong **Lịch sử** và **Dashboard**. Đặt thiết bị dưới sự giám sát khi demo.

Kiosk so khớp cosine với ngưỡng 0,60 như pipeline hiện tại. Nếu hơn một nhân viên đạt ngưỡng, Kiosk từ chối lượt chấm công. Chưa có hiệu chỉnh độ chính xác 1:N trên tập nhân viên thật. Chưa có Liveness Detection. Ảnh và video phát lại có thể qua đối sánh, và ảnh gửi qua URL công khai đi qua Cloudflare.

## Dừng và sao lưu

Nhấn **Ctrl+C** ở terminal Tunnel trước để ngắt URL công khai. Nhấn **Ctrl+C** ở terminal Waitress tương ứng để dừng origin hoặc bản local. Các script chạy foreground và có terminal riêng để kiểm soát vòng đời tiến trình.

Để sao lưu đơn giản, dừng cả Waitress lẫn Flask development server nếu chúng dùng cùng SQLite. Sao chép tệp SQLite đang dùng vào thư mục riêng tư có ngày giờ. Nếu còn `-wal` hoặc `-shm`, dùng SQLite Online Backup API với `Connection.backup()` để lấy bản sao nhất quán. Tránh chỉ sao chép tệp DB đang được ghi. Bản sao SQLite chứa hồ sơ khuôn mặt web và phải được bảo vệ như dữ liệu gốc. Nếu cần giữ dữ liệu desktop, sao lưu riêng `data/faces/` và các dữ liệu desktop liên quan. Giới hạn quyền truy cập, lưu mã hóa nếu có thể và giữ mọi bản sao ngoài Git. Kiểm tra bản sao trên tệp riêng trước khi phục hồi.

## Lỗi thường gặp và giới hạn

- Cổng bận. Kiểm tra tiến trình nghe 8080 hoặc 8081 rồi đóng đúng dịch vụ. Không trỏ Tunnel vào 8081 hoặc Flask development server.
- HTTP 502. Waitress có thể chưa chạy. Kiểm tra terminal origin và cổng 8080.
- HTTP 400 với thông báo `Host ... is not trusted`. Nếu cloudflared đang trỏ vào cổng 8081, dừng cloudflared bằng Ctrl+C rồi chạy lại `start_tunnel.ps1` để dùng cổng 8080. Dùng hostname **vừa được cấp** khi khởi động origin Tunnel. Chế độ local 8081 chỉ chấp nhận `localhost` và `127.0.0.1`. Nếu đã trỏ đúng cổng, đối chiếu hostname cấu hình với URL hiện tại và truy cập bằng HTTPS.
- Quick Tunnel không khởi tạo. Kiểm tra Internet, DNS và terminal. Hồ sơ Cloudflare có `config.yml` hoặc `config.yaml` khiến script dừng để tránh dùng nhầm cấu hình. Dùng hồ sơ phù hợp hoặc xử lý cấu hình hiện có trước khi thử lại.
- Camera không mở. Kiểm tra HTTPS, quyền camera của trang, quyền camera Windows và ứng dụng khác đang giữ webcam.
- HTTP 429 hoặc 503 khi nhận diện. Chờ rồi thử lại. Kiểm tra tải CPU, RAM và mạng trên máy Windows.

Website hoạt động khi máy Windows đang bật, có Internet, Waitress và Tunnel đều đang chạy. URL ngẫu nhiên có thể đổi khi Tunnel khởi động lại. Quick Tunnel phù hợp cho demo đồ án ngắn, không có SLA và không yêu cầu vận hành 24/7. Hiệu năng phụ thuộc CPU, RAM và mạng máy cá nhân. Cloudflare giới hạn 200 yêu cầu đang xử lý và Quick Tunnel không hỗ trợ SSE. [Giới hạn Quick Tunnel](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/)
## Nâng cấp quản lý nhiều đơn vị

Sao lưu SQLite trước khi chạy migration `f54af8010bc1`. Khởi động lại mọi Waitress đang dùng cùng database sau nâng cấp, kể cả origin Tunnel nếu đang chạy. Đăng nhập bằng Super Admin hiện có, vào **Quản lý tài khoản** và tạo tên lớp hoặc đơn vị. Tạo Admin, chọn đơn vị, đặt mật khẩu ban đầu và chọn yêu cầu đổi mật khẩu nếu cần. Chuyển thông tin đăng nhập riêng cho Admin.

Nút **Mở đơn vị** áp dụng cho toàn bộ tab trong cùng phiên Super Admin. Admin cấp dưới vào thẳng đơn vị đã cấp. Người quản lý trên máy khác chỉ cần trình duyệt và webcam nếu dùng điểm danh. Chỉ cho thiết bị khác truy cập bằng URL HTTPS của Tunnel.
## Thùng rác sinh viên và bản sao lưu

Trong **Danh sách sinh viên**, chọn **Xóa** và xác nhận đúng tên/MSSV. Tìm hồ sơ trong **Thùng rác** để **Khôi phục** hoặc **Xóa vĩnh viễn**. Khi xóa vĩnh viễn, nhập lại MSSV và mật khẩu của tài khoản quản lý đang đăng nhập. Nếu MSSV đã được dùng lại, đổi MSSV của hồ sơ đang dùng trước khi khôi phục. Hồ sơ được khôi phục về trạng thái hoạt động trước khi xóa.

Xóa vĩnh viễn gỡ hồ sơ và embedding trong SQLite hiện hành. Luồng web không lưu ảnh đăng ký gốc trong kho ảnh riêng. Báo cáo giữ lớp, ngày và giờ điểm danh, với tên, MSSV và liên kết hồ sơ đã gỡ. Dữ liệu desktop, SQLite backup, snapshot tệp, bản Excel đã tải và các trang WAL cũ có vòng đời riêng. Đừng coi thao tác trong ứng dụng là xóa mọi bản sao vật lý.

Người quản trị dữ liệu cần kiểm kê và giới hạn truy cập bản sao có thông tin sinh trắc học, áp dụng hạn lưu đã thống nhất và hủy bản sao hết hạn theo chính sách. Khi cần phục hồi backup cũ, phục hồi vào môi trường cô lập, đối chiếu và thực hiện lại các yêu cầu xóa trước khi mở truy cập. Với yêu cầu làm sạch WAL hoặc phương tiện lưu trữ, lên lịch bảo trì riêng sau khi dừng các tiến trình đang dùng SQLite.
