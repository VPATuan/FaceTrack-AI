# Phân tích mã nguồn DA1

DA1 hiện là ứng dụng desktop nhận diện khuôn mặt. Ứng dụng lấy ảnh từ webcam của máy chạy chương trình, đăng ký mẫu theo thư mục và hiển thị tên cùng điểm tương đồng. Mã nguồn hiện tại chưa có nghiệp vụ chấm công, tài khoản, API, cơ sở dữ liệu hay giao diện web.

## 1. Cấu trúc dự án

```text
D:\DA1
├── main.py
├── UI/
│   ├── main_window.py
│   └── __pycache__/
├── cam/
│   ├── _init.py
│   └── cam.py
├── collector/
│   ├── data_collector.py
│   └── __pycache__/
├── detector/
│   ├── face_detector.py
│   └── __pycache__/
├── recognizer/
│   ├── face_recognizer.py
│   └── __pycache__/
├── data/
│   └── faces/            # 2 thư mục mẫu, mỗi thư mục 100 tệp JPG
├── .idea/
│   ├── .gitignore
│   ├── DA1.iml
│   ├── misc.xml
│   ├── modules.xml
│   ├── workspace.xml
│   └── inspectionProfiles/profiles_settings.xml
├── .venv/               # Môi trường Python cục bộ
└── docs/
    └── CODEBASE_ANALYSIS.md
```

Đã đọc toàn bộ 7 tệp Python của dự án và kiểm tra cấu hình PyCharm liên quan. `__pycache__` chứa bytecode sinh tự động. Thư mục ảnh được kiểm kê bằng số lượng tệp, không mở ảnh hay ghi tên thư mục cá nhân vào báo cáo. Với `.venv`, kiểm tra giới hạn ở cấu hình interpreter, metadata gói, import và các hàm thư viện trực tiếp liên quan đến mô hình.

## 2. Chức năng từng tệp Python

| Tệp | Chức năng và liên kết thực tế |
| --- | --- |
| `main.py` | Điểm vào. Import `run_app` từ `UI.main_window`, gọi khi chạy trực tiếp. |
| `UI/main_window.py` | Tạo `QApplication` và `MainWindow` bằng PySide6. Dựng khung preview, nhãn trạng thái, tên, điểm tương đồng, nút nhận diện, dừng, thu mẫu và thoát. Khởi tạo detector và recognizer khi tạo cửa sổ. Quản lý webcam trực tiếp, gọi suy luận qua `QTimer`, vẽ kết quả và chuyển khung hình thành `QImage`/`QPixmap`. Khi thu mẫu, nhả webcam của UI trước khi gọi collector. |
| `cam/cam.py` | Lớp `Camera` bọc `cv2.VideoCapture`, nhận ID mặc định 0. `open` mở thiết bị, `read` trả khung hình hoặc `None` nếu đọc thất bại, `release` nhả thiết bị. Không có import hoặc lời gọi đến lớp này trong luồng chạy hiện tại. |
| `cam/_init.py` | Tệp rỗng, 0 byte. Tên thực tế là `_init.py`, không phải tên đặc biệt `__init__.py`. |
| `collector/data_collector.py` | `DataCollector.collect_from_camera` mở webcam riêng, chọn một khuôn mặt, cắt và ghi JPG, vẽ preview trong cửa sổ OpenCV, đọc phím dừng. Nhận detector qua tham số. |
| `detector/face_detector.py` | `FaceDetector` bọc MTCNN từ `facenet_pytorch`. `detect` nhận khung BGR, chuyển RGB, trả danh sách hộp tọa độ nguyên `(x1, y1, x2, y2)` và độ tin cậy dạng số thực. |
| `recognizer/face_recognizer.py` | `FaceRecognizer` tải mô hình tạo embedding, tạo vector từ ảnh cắt, tính mẫu đại diện theo người từ ảnh trên đĩa và tìm ứng viên có điểm cosine cao nhất. Danh sách mẫu nằm trong `known_faces` ở bộ nhớ tiến trình. |

## 3. Mô hình và luồng dữ liệu thực tế

### Phát hiện khuôn mặt

- [FaceDetector](/D:/DA1/detector/face_detector.py:5) dùng MTCNN, một chuỗi ba mạng P-Net, R-Net và O-Net để đề xuất và tinh chỉnh vùng mặt. Mã đặt `keep_all=True` và `min_face_size=40`. Ngưỡng mặc định ba tầng của phiên bản cài đặt là `[0.6, 0.7, 0.7]`. Detector chạy CPU với cấu hình hiện tại.
- Mã gọi `model.detect(rgb_frame)` và sử dụng hộp cùng xác suất. Collector và UI tự cắt từ ảnh BGR gốc theo hộp. Mã không dùng landmark để căn chỉnh mặt và không dùng bước trích ảnh mặt của MTCNN.

### Thu mẫu

1. [MainWindow.start_collection](/D:/DA1/UI/main_window.py:542) lấy tên đã bỏ khoảng trắng đầu cuối, kiểm tra rỗng, dừng timer và nhả webcam đang nhận diện. Collector tạo thư mục con theo tên rồi mở `VideoCapture(0)`.
2. [DataCollector](/D:/DA1/collector/data_collector.py:18) phát hiện các khuôn mặt mỗi khung. Nếu có kết quả, chọn hộp có diện tích lớn nhất, giới hạn tọa độ theo kích thước ảnh và cắt mặt.
3. Ghi ảnh cắt khi vùng hợp lệ, độ tin cậy **lớn hơn 0,90** và chỉ số khung chia hết cho 5. Mỗi lượt ghi tối đa 100 mẫu theo bộ đếm của chương trình, từ `0000.jpg`. Vòng lặp kết thúc khi đủ mẫu, người dùng nhấn `q` hoặc webcam không trả được khung.
4. Khi quay lại nhận diện, cờ `recognizer_loaded` đã được đặt lại để UI nạp mẫu từ đĩa. Không có thao tác huấn luyện mô hình trong bước thu mẫu.

### Tạo embedding và xây mẫu đại diện

1. [FaceRecognizer](/D:/DA1/recognizer/face_recognizer.py:14) chọn CUDA nếu PyTorch báo khả dụng, nếu không chọn CPU. Khởi tạo `InceptionResnetV1(pretrained="vggface2")` ở chế độ `eval()`. VGGFace2 là nguồn dữ liệu tiền huấn luyện của trọng số. Chế độ mặc định `classify=False` trả embedding 512 chiều.
2. [get_embedding](/D:/DA1/recognizer/face_recognizer.py:37) giả định ảnh ba chiều đầu vào là BGR và đổi sang RGB. Sau đó qua Pillow, resize thành `160 × 160`, chuyển NumPy thành tensor float, hoán vị HWC sang CHW và chuẩn hóa pixel theo `(x - 127.5) / 128.0`. Thêm chiều batch, chuyển sang thiết bị suy luận, chạy với `torch.no_grad()`, rồi trả vector NumPy đã chuẩn hóa L2 nếu norm dương.
3. [load_known_faces](/D:/DA1/recognizer/face_recognizer.py:113) duyệt thư mục con dưới `data/faces`. Mỗi thư mục được xem là một danh tính. Mở từng tệp qua Pillow, tính embedding, lấy trung bình theo từng chiều rồi chuẩn hóa L2 lần nữa. Người không có ảnh xử lý thành công bị bỏ qua. Mẫu đại diện chỉ giữ trong RAM và được tính lại khi nạp.
4. **Phát hiện lệch kênh màu qua mã nguồn.** Ảnh webcam là BGR và được đổi sang RGB đúng ở `get_embedding`. Ảnh mẫu đã là RGB sau `Image.open(...).convert("RGB")` nhưng vẫn đi qua phép BGR → RGB, khiến kênh đỏ và xanh dương bị đảo so với luồng webcam. Chưa đo ảnh hưởng lên độ chính xác. Nếu chuẩn hóa hợp đồng màu ở giai đoạn sau, cần tạo lại embedding theo cùng pipeline và đánh giá lại ngưỡng trước khi chấm công thật.

### Nhận diện trực tiếp

[update_frame](/D:/DA1/UI/main_window.py:368) chạy khi timer được cấu hình 30 ms. Mỗi lượt đọc một khung, phát hiện mặt, cắt từng vùng không rỗng và gọi [recognize](/D:/DA1/recognizer/face_recognizer.py:214). Chu kỳ 30 ms là cấu hình timer, tốc độ thực tế phụ thuộc thời gian suy luận.

`recognize` thực hiện định danh **1:N** bằng phép duyệt tuyến tính qua một vector đại diện cho mỗi người. `np.dot(query, reference)` tương đương cosine similarity với hai vector đơn vị. Chương trình lấy điểm cao nhất, chấp nhận tên nếu điểm **từ 0,60 trở lên**, trả `Unknown` cùng điểm cao nhất nếu dưới ngưỡng. Nếu danh sách rỗng, trả `("Unknown", 0.0)`. Điểm cosine không phải xác suất nhận diện. Luồng này xử lý mọi mặt tìm được và không áp dụng bộ lọc > 0,90 của bước thu mẫu.

## 4. Python, PyCharm và thư viện

| Hạng mục | Kết quả kiểm tra tại máy |
| --- | --- |
| Interpreter chạy được | `D:\DA1\.venv\Scripts\python.exe`, CPython 3.11.9, Windows AMD64. `sys.prefix` khác `sys.base_prefix`. |
| Virtual environment | `pyvenv.cfg` trỏ tới Python311 trong hồ sơ Windows và đặt `include-system-site-packages = false`. Shell kiểm tra không có `VIRTUAL_ENV` và không tìm thấy `python` hoặc `py` trên PATH. Đã chạy bằng đường dẫn đầy đủ của venv. |
| PyCharm | `.idea/misc.xml` ghi SDK dự án và Black là `Python 3.14 (DA1)`. `.idea/DA1.iml` ghi SDK module `Python 3.11 (DA1)` và loại trừ `.venv` khỏi nội dung module. Cần đối chiếu interpreter của Run Configuration trong PyCharm trước khi chạy hoặc tái tạo môi trường. |
| AI | `facenet-pytorch 2.5.3`, `torch 2.2.2+cpu`, `torchvision 0.17.2+cpu`. PyTorch không có CUDA build, `torch.cuda.is_available()` trả `False`. |
| Ảnh và giao diện | `opencv-python 5.0.0.93` (import `cv2` báo 5.0.0), `numpy 1.26.4`, `pillow 10.2.0`, `PySide6 6.11.2` cùng `PySide6_Addons`, `PySide6_Essentials` và `shiboken6` cùng phiên bản. |
| Công cụ cài đặt | `pip 26.2.1`, `setuptools 65.5.0`. Chưa có manifest hoặc lockfile phụ thuộc trong cây dự án. |
| Phụ thuộc đã cài khác | `certifi 2026.7.22`, `charset-normalizer 3.5.2`, `colorama 0.4.6`, `filelock 4.0.8`, `fsspec 2026.9.0`, `idna 3.20`, `Jinja2 3.1.6`, `MarkupSafe 3.0.3`, `mpmath 1.3.0`, `networkx 3.6.1`, `requests 2.34.2`, `sympy 1.14.0`, `tqdm 4.70.1`, `typing_extensions 4.16.0`, `urllib3 2.8.0`. |

- **Xung đột dependency.** `pip check` báo `opencv-python 5.0.0.93` yêu cầu `numpy>=2` với Python từ 3.9, trong khi môi trường cài `numpy 1.26.4`. Cả hai vẫn import thành công trong phiên kiểm tra. Cần xác minh tổ hợp tương thích trong môi trường thử nghiệm riêng trước khi thay đổi cấu hình phụ thuộc.
- **Trọng số lúc khởi động.** Gói cài đặt tải `20180402-114759-vggface2.pt` từ bản phát hành của thư viện nếu cache mặc định của PyTorch thiếu tệp. Tệp không hiện diện trong cache mà interpreter kiểm tra nhìn thấy. Vì UI khởi tạo recognizer ngay trong constructor, máy thiếu cache có thể cần mạng hoặc thất bại ngay khi mở cửa sổ. Khi triển khai, chuẩn bị checkpoint cùng kiến trúc và phiên bản đã xác minh, kiểm tra khả năng khởi động ngoại tuyến.
- **Phạm vi xác minh.** Cả 7 tệp phân tích cú pháp được. Các thư viện chính và `main` import được. Đã khởi tạo detector và chạy trên một ảnh đen tổng hợp, kết quả là không có hộp. Đã kiểm tra lớp đầu ra embedding có 512 chiều mà không tải trọng số. Chưa chạy giao diện, webcam hoặc kiểm thử nhận diện đầu cuối. Không có số đo độ chính xác hay độ trễ thực tế. Không cài gói, tải checkpoint hoặc đọc ảnh người dùng trong quá trình kiểm tra.

## 5. Khả năng tái sử dụng và phụ thuộc desktop

| Thành phần | Hướng sử dụng cho FaceTrack AI |
| --- | --- |
| `FaceDetector.detect` | Tái sử dụng ở backend sau khi giải mã ảnh hợp lệ thành BGR. MTCNN không cần biết nguồn ảnh đến từ webcam, trình duyệt hay tệp. |
| `FaceRecognizer.get_embedding` | Tái sử dụng mô hình và quy trình embedding. Trước khi dùng với dữ liệu thật, thống nhất màu đầu vào, kiểm tra chất lượng ảnh và xác minh với cùng phiên bản pipeline ở cả đăng ký lẫn chấm công. |
| Trung bình, chuẩn hóa L2, cosine | Tái sử dụng phép tính. Phần duyệt thư mục và tra `known_faces` toàn cục cần thay bằng truy xuất mẫu theo ID. So sánh 1:1 với mẫu gắn tài khoản phù hợp cho MVP có đăng nhập. |
| Logic chọn hộp, cắt mặt và lọc mẫu | Tái sử dụng từng bước từ collector và UI. Luồng web có thể yêu cầu một khuôn mặt duy nhất trước khi chấp nhận ảnh. |
| `cam/cam.py`, `collect_from_camera` và các phương thức camera của `MainWindow` | Phụ thuộc webcam cục bộ. Trình duyệt của nhân viên sẽ quản lý thiết bị, preview và quyền camera. `VideoCapture(0)` trên server chỉ truy cập thiết bị gắn với server. |
| `cv2.imshow`, `waitKey`, PySide6, `QTimer`, `QImage`, `QPixmap` | Phụ thuộc giao diện desktop. Web thay bằng preview và điều khiển phía trình duyệt. Các phép xử lý ảnh OpenCV trong pipeline vẫn dùng được phía máy chủ. |
| `main.py` | Giữ làm điểm vào desktop. Website sẽ có điểm vào riêng ở giai đoạn triển khai. |

## 6. Git và phương án sao lưu

Không thấy `.git` trong `D:\DA1` hoặc thư mục gốc `D:\`. Shell không tìm thấy `git` trên PATH và không thấy executable tại các vị trí Git for Windows phổ biến đã kiểm tra. Vì vậy chưa xác nhận được nhánh, lịch sử commit, remote hay working tree bằng lệnh Git. `.idea/.gitignore` chỉ bỏ qua một số tệp IDE trong `.idea`, không bảo vệ `data/` ở cấp dự án.

1. Tạo bản sao lưu cục bộ có mốc thời gian cho 7 tệp mã nguồn và tài liệu dự án. Loại `.venv/`, `__pycache__/`, cấu hình IDE cá nhân và `data/` khỏi bản sao dành cho mã nguồn. Xác minh mở được bản sao và đối chiếu SHA-256 khi cần.
2. Sau khi xác nhận interpreter, ghi lại phiên bản Python, danh sách gói và nguồn checkpoint trong tài liệu môi trường. Danh sách hiện tại là bản ghi kiểm kê, còn xung đột `pip check` cần được giải quyết riêng trước khi dùng làm cấu hình triển khai.
3. Khi thiết lập Git, thêm `.gitignore` ở gốc cho `data/`, `.venv/`, `__pycache__/`, `*.pyc`, cấu hình cá nhân, bí mật và checkpoint cục bộ trước khi stage. Kiểm tra danh sách stage, tạo commit mốc desktop và triển khai web trên nhánh riêng. Chỉ dùng remote riêng tư đã được phép và chỉ đưa mã nguồn đã rà soát lên remote.
4. Nếu cần sao lưu tập mẫu, dùng bản sao cục bộ mã hóa và giới hạn quyền truy cập. Ảnh và các embedding tạo từ ảnh đều cần nằm ngoài Git.

Đây là phương án đề xuất. Giai đoạn phân tích chưa tạo bản sao, khởi tạo Git hoặc đẩy dữ liệu ra ngoài.

## 7. Rủi ro khi chuyển lên web

| Ưu tiên | Phát hiện và tác động | Hướng xử lý ở giai đoạn triển khai |
| --- | --- | --- |
| Cao | RGB/BGR khác nhau giữa ảnh mẫu và ảnh webcam. Ngưỡng 0,60 được gắn cứng, chưa có kết quả đánh giá sai nhận và sai từ chối trên thiết bị thực tế. | Thống nhất kiểu ảnh đầu vào và tạo lại mẫu đại diện theo pipeline đã xác minh. Đánh giá với nhiều camera, ánh sáng và góc mặt. Đo tỷ lệ chấp nhận nhầm và từ chối nhầm trước khi chốt ngưỡng. |
| Cao | Pipeline chấp nhận ảnh 2D và chưa có kiểm tra người thật. Có nguy cơ chấm công hộ bằng ảnh hoặc video. | Xác thực tài khoản, thiết kế xác minh người thật phù hợp, giới hạn lượt thử và có luồng xử lý thủ công khi kết quả không đủ tin cậy. |
| Cao | Tên nhập được ghép trực tiếp vào đường dẫn. Lượt thu mới bắt đầu lại từ `0000.jpg`, có thể ghi đè ảnh cũ. `imwrite` trả về trạng thái nhưng mã vẫn tăng bộ đếm dù ghi thất bại. | Dùng ID do máy chủ cấp, tách tên hiển thị khỏi đường dẫn, quản lý phiên đăng ký và chỉ xác nhận mẫu sau khi lưu thành công. |
| Cao | Tên thư mục là danh tính duy nhất, không có xác thực hay phân quyền. Nhật ký hiện in tên và có thể in đường dẫn ảnh khi lỗi. | Dùng ID ổn định gắn tài khoản và phạm vi tổ chức. Kiểm soát truy cập mẫu, mã hóa lưu trữ, hạn chế ghi dữ liệu nhận dạng vào log, xác định thời hạn giữ và quy trình xóa. |
| Cao | Chưa có bản ghi chấm công. Nhiều thiết bị và lần thử lại có thể tạo trùng hoặc ghi sai người nếu kết quả AI được dùng trực tiếp. | Kiểm tra quyền và danh tính ở server, ghi giờ server, dùng giao dịch cùng khóa chống trùng theo quy tắc nghiệp vụ, giữ lịch sử kiểm toán. |
| Cao | Endpoint nhận ảnh từ Internet có thể bị lạm dụng hoặc làm cạn CPU/RAM. | Xác thực yêu cầu, giới hạn dung lượng, số pixel, tần suất và thời gian xử lý, kiểm tra định dạng sau giải mã và không ghi payload ảnh vào log. Dùng HTTPS và áp quyền truy cập tại từng thao tác. |
| Trung bình | MTCNN và embedding chạy đồng bộ trong vòng sự kiện Qt. Tải lại toàn bộ ảnh và duyệt 1:N sẽ tốn tài nguyên khi tăng số người hoặc thiết bị. | Nạp mô hình một lần mỗi tiến trình suy luận, đo độ trễ và công suất trên CPU trước khi quy hoạch worker. Lưu embedding có phiên bản, giới hạn đồng thời và ưu tiên xác minh 1:1. |
| Trung bình | Nhánh mở camera thất bại vẫn có thể hiện `Recognition running`. Nhãn kết quả giữ giá trị cũ khi mất mặt, và khi có nhiều mặt thì nhãn chỉ giữ kết quả xử lý cuối. Collector thiếu `try/finally` quanh vòng lặp. | Cho web trạng thái rõ ràng khi camera bị từ chối, ảnh thiếu mặt hoặc có nhiều mặt. Chỉ báo thành công sau khi server xác nhận sự kiện chấm công. |
| Trung bình | `data/faces` phụ thuộc thư mục làm việc. Cache checkpoint, SDK PyCharm và dependency chưa đồng nhất khiến việc tái tạo môi trường dễ thất bại. | Cấu hình rõ nơi lưu và phiên bản mô hình. Kiểm tra khởi động ngoài PyCharm trong một môi trường sạch riêng trước khi triển khai. |

## 8. Lộ trình đề xuất cho FaceTrack AI

1. **Giữ mốc desktop và chuẩn hóa đầu vào AI.** Sao lưu mã, xác nhận môi trường, giữ MTCNN và InceptionResnetV1/VGGFace2. Xác định hợp đồng ảnh BGR hoặc RGB rõ ràng tại biên và kiểm thử bằng ảnh tổng hợp trước khi đánh giá bằng dữ liệu được phép dùng. Chưa nhập dữ liệu sinh trắc học hiện có sang hệ thống mới trong bước này.
2. **Xây MVP xác minh 1:1.** Một lựa chọn là Django + PostgreSQL cho tài khoản, phiên đăng nhập, quyền quản trị và dữ liệu chấm công. Trình duyệt dùng `getUserMedia` để lấy ảnh sau khi người dùng cấp quyền. Gửi một ảnh khi đăng ký hoặc chấm công qua HTTPS tới backend. Backend kiểm tra đúng một khuôn mặt, tạo embedding bằng pipeline hiện có và xác minh với mẫu của tài khoản đang đăng nhập. Thiết bị dùng chung cần có phiên được cấp quyền và nhân viên xác định danh tính trước khi xác minh.
3. **Lưu dữ liệu theo ID, với nghiệp vụ chấm công riêng.** Mô hình dữ liệu tối thiểu gồm tài khoản, hồ sơ nhân viên, mẫu khuôn mặt có phiên bản pipeline và sự kiện vào/ra. Cân nhắc thêm tổ chức và thiết bị khi có nhu cầu quản lý nhiều đơn vị hoặc kiosk. Khi xác minh đạt yêu cầu, server mới quyết định ghi sự kiện dựa trên quyền, giờ máy chủ và quy tắc chống trùng. Lưu ảnh gốc chỉ khi có nhu cầu và quyền phù hợp. Embedding cũng cần kiểm soát truy cập.
4. **Thử nghiệm nhiều thiết bị rồi mở truy cập Internet.** Kiểm tra trình duyệt, quyền camera, lỗi mạng, thao tác lặp, chống chấm công hộ, độ chính xác và tải đồng thời. Triển khai với HTTPS, quản lý bí mật, sao lưu và giám sát. Nếu sau này cần kiosk tự tìm người 1:N, giới hạn tìm kiếm trong phạm vi được cấp quyền và hiệu chỉnh ngưỡng riêng trên số lượng danh tính dự kiến.

Các lựa chọn kiến trúc trên phục vụ giai đoạn tiếp theo. Thay đổi duy nhất của giai đoạn này là tài liệu phân tích.
