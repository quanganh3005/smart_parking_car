# SmartParking — Bãi đỗ xe thông minh

SmartParking là hệ thống quản lý bãi đỗ xe ( chạy demo với 4 chỗ ), gồm GUI viết bằng Python/PyQt5, bộ điều khiển ESP32 chạy qua platformio, đọc biển số từ camera, hiển thị trạng thái các ô A1–A4, tính phí và lưu lịch sử gửi xe vào CSV. ESP32 đọc cảm biến IR, điều khiển servo, cập nhật LCD và xử lý RFID.

ESP32 phát mạng Wi‑Fi riêng. Máy tính kết nối mạng đó để ứng dụng trao đổi với ESP32 qua TCP. Luồng nhận diện trên máy tính dùng hai model YOLO đã xuất sang ONNX. Model thứ nhất khoanh vùng biển số, model thứ hai đọc các ký tự trong vùng đã cắt.

## Cấu trúc dự án

| Thư mục hoặc tệp | Nhiệm vụ |
| --- | --- |
| [computer vision/](computer%20vision/) | Model và mã xử lý ảnh, nhận diện biển số. |
| [giao diện/](giao%20di%E1%BB%87n/) | Ứng dụng PyQt5, điều khiển camera, kết nối ESP32 và lưu lịch sử. |
| [parking_car/](parking_car/) | Dự án PlatformIO chứa firmware ESP32. |
| [hardware/](hardware/) | Danh sách linh kiện và sơ đồ đấu nối. |
| `.venv/` | Môi trường Python dùng khi chạy mã nguồn trên máy phát triển. |

### `computer vision/`

| Tệp hoặc thư mục | Nhiệm vụ |
| --- | --- |
| `reference_plate_recognizer.py` | Điều phối nhận diện. Tìm vùng biển, cắt ảnh, đọc ký tự và trả về biển số, điểm tin cậy, ảnh cắt. |
| `plate_onnx.py` | Chuẩn bị ảnh, chạy model bằng ONNX Runtime trên CPU và lọc các khung dự đoán trùng nhau. |
| `reference_deskew.py` | Tăng tương phản và hiệu chỉnh độ nghiêng trước khi đọc ký tự. |
| `reference_ocr.py` | Sắp xếp các ký tự theo vị trí để ghép thành biển số. |
| `plate_characters.py` | Chuẩn hóa biển số và xử lý một số trường hợp ký tự dễ nhầm. |
| `plate_recognizer.py` | Cung cấp tên `PlateRecognizer` cho các script sử dụng tên lớp này. |
| `models/LP_detector_nano_61.onnx` | Model phát hiện vị trí biển số. |
| `models/LP_ocr_nano_62.onnx` | Model nhận diện ký tự trong ảnh biển số. |
| `models/LP_detector_nano_61.pt`, `models/LP_ocr_nano_62.pt` | Trọng số PyTorch dùng khi xuất lại model ONNX. |
| `export_reference_onnx.py` | Chuyển hai model `.pt` sang `.onnx`. Bước xuất model dùng PyTorch và ONNX. |
| `yolov5_reference/models/`, `yolov5_reference/utils/` | Mã YOLOv5 tham chiếu dùng để nạp trọng số trong bước xuất model. |
| `utilne.py` | Tiện ích nhận diện thử nghiệm dựa trên EasyOCR. Luồng nhận diện của giao diện đi qua `plate_onnx.py`. |
| `LICENSE`, `yolov5_reference/LICENSE` | Thông tin giấy phép đi kèm các phần mã tham chiếu. |

### `giao diện/`

| Tệp | Nhiệm vụ |
| --- | --- |
| `main_bw.py` | Điểm chạy ứng dụng. Nạp giao diện và cập nhật ảnh camera, biển số, sơ đồ, số liệu và bảng lịch sử. |
| `parking_bw.ui`, `logo.png` | Bố cục thiết kế trong Qt Designer và ảnh logo. |
| `parking_controller.py` | Nối các nút với thao tác xe vào, xe ra, barrier và kết nối ESP32. Nhận trạng thái từ ESP32 và yêu cầu ghi lịch sử. |
| `parking_automation.py` | Điều phối nhận diện và luồng xe qua cổng. Ghép biển số với tín hiệu làn và chờ ESP32 xác nhận lượt xe. |
| `esp_wifi.py` | Quản lý kết nối TCP đến ESP32, gửi lệnh và nhận trạng thái. |
| `camera_lane.py` | Mở, đóng, lấy khung hình camera và cập nhật ảnh xem trước. |
| `plate_camera.py` | Gọi bộ nhận diện biển số trên luồng xử lý dành riêng cho camera và trả kết quả về giao diện. |
| `parking_logic.py` | Quản lý chỗ đỗ, bản ghi vào/ra, bảng giá, tính phí và đọc/ghi CSV. |
| `lich_su_gui_xe.csv` | Lịch sử khi chạy từ mã nguồn. |
| `verticalbutton.py` | Lớp nút chữ xoay dùng khi thử tùy chỉnh giao diện. |

### `parking_car/`

| Tệp hoặc thư mục | Nhiệm vụ |
| --- | --- |
| `platformio.ini` | Khai báo môi trường `esp32doit-devkit-v1`, framework Arduino, thư viện và tốc độ Serial 115200. |
| `src/main.cpp` | Khai báo GPIO. Đọc IR và RFID, điều khiển servo và LCD, xử lý trạng thái của barrier. |
| `src/gui_wifi.cpp` | Tạo điểm phát Wi‑Fi và máy chủ TCP. Nhận lệnh từ ứng dụng và trả trạng thái barrier, làn xe, ô đỗ và kết quả lượt xe. |
| `include/wifi_config.example.h` | Tên mạng Wi‑Fi mặc định nằm trong tệp mẫu. Tạo `wifi_config.h` bên cạnh để đặt tên mạng và mật khẩu riêng cho ESP32 của bạn. |
| `include/gui_wifi.h` | Khai báo giao diện mô-đun Wi‑Fi và các hàm phần cứng mà mô-đun sử dụng. |
| `compile_commands.json` | Thông tin biên dịch cho công cụ phân tích mã C/C++. |
| `lib/README`, `include/README`, `test/README` | Hướng dẫn vị trí đặt thư viện nội bộ, header và mã kiểm thử theo cấu trúc PlatformIO. |

Các thư mục `__pycache__` và `.pio` là dữ liệu do Python và PlatformIO tạo trong quá trình chạy hoặc biên dịch.

## Kết nối phần cứng

Bảng dưới đây ghi các chân tín hiệu theo [main.cpp](parking_car/src/main.cpp).

| Thiết bị | Chân tín hiệu ESP32 |
| --- | --- |
| Servo barrier | GPIO32 |
| IR phía ngoài và IR phía trong | GPIO17 và GPIO16 |
| IR các ô A1, A2, A3, A4 | GPIO25, GPIO26, GPIO27, GPIO14 |
| RFID RC522 | MOSI GPIO23, MISO GPIO19, SS GPIO5, SCK GPIO18, RST GPIO4 |
| LCD I²C | SDA GPIO21, SCL GPIO22 |

## Đổi tên Wi‑Fi hoặc mật khẩu

1. Từ thư mục gốc, sao chép cấu hình mẫu nếu chưa có tệp cấu hình riêng.

   ```powershell
   Copy-Item ".\parking_car\include\wifi_config.example.h" ".\parking_car\include\wifi_config.h"
   ```

2. Mở `parking_car/include/wifi_config.h` rồi sửa `PARKING_WIFI_SSID` và `PARKING_WIFI_PASSWORD`. Tệp này được Git bỏ qua. Firmware dùng [cấu hình mẫu](parking_car/include/wifi_config.example.h) khi chưa có tệp riêng.

3. Nạp lại firmware. Sau khi ESP32 khởi động, chọn tên Wi‑Fi mới trong Windows và nhập mật khẩu vừa đặt.
4. Khi đổi tên mạng, bạn có thể cập nhật chữ hiển thị trong widget `lblEspWifi` ở [parking_bw.ui](giao%20di%E1%BB%87n/parking_bw.ui) để giao diện ghi đúng tên.

Ứng dụng mặc định kết nối tới **`192.168.4.1:4210`**. Nếu đổi IP hoặc cổng TCP, cập nhật cả `guiIp` hoặc `GUI_PORT` trong firmware và `ESP_HOST` hoặc `ESP_PORT` trong ứng dụng. [gui_wifi.cpp](parking_car/src/gui_wifi.cpp) · [esp_wifi.py](giao%20di%E1%BB%87n/esp_wifi.py)

## 1. Tạo môi trường Python

Sau khi `git clone`, mở thư mục gốc của bản clone trong VS Code. Đây là thư mục chứa `giao diện`, `computer vision` và `parking_car`. Mở terminal **PowerShell** tại thư mục này. Nếu chưa có `.venv`, dùng Python 3.11 để tạo môi trường.

```powershell
py -3.11 -m venv .venv
```

## 2. Cài thư viện vào môi trường

Từ thư mục gốc của dự án, chạy lệnh sau để cài thư viện vào `.venv`.

```powershell
& ".\.venv\Scripts\python.exe" -m pip install -r requirements.txt
```

## 3. Bật môi trường Python

Tại thư mục gốc, chạy lệnh kích hoạt trong PowerShell.

```powershell
& ".\.venv\Scripts\Activate.ps1"
python --version
```

Khi thấy `(.venv)` ở đầu dòng lệnh, terminal đã dùng Python trong môi trường dự án. Mỗi khi mở terminal mới, chạy lại lệnh kích hoạt.

Nếu PowerShell chặn `Activate.ps1`, cho phép chạy script trong phiên PowerShell hiện tại rồi kích hoạt lại.

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
& ".\.venv\Scripts\Activate.ps1"
```

## 4. Biên dịch và nạp firmware ESP32

1. Mở dự án trong VS Code có cài **PlatformIO IDE**.
2. Cắm ESP32 vào máy bằng cáp USB truyền dữ liệu.
3. Sau khi `git clone`, mở thư mục gốc của bản clone trong VS Code. Trong terminal PowerShell ở thư mục này, chạy các lệnh sau. `Set-Location` đi vào thư mục `parking_car` chứa `platformio.ini`.

   ```powershell
   Set-Location ".\parking_car"
   $pio = "$env:USERPROFILE\.platformio\penv\Scripts\pio.exe"
   & $pio run -e esp32doit-devkit-v1
   & $pio run -e esp32doit-devkit-v1 -t upload
   ```

   Ví dụ với đường dẫn trên máy của mình.

   ```powershell
   Set-Location "D:\code\PJR KTLT\parking_car"
   $pio = "$env:USERPROFILE\.platformio\penv\Scripts\pio.exe"
   & $pio run -e esp32doit-devkit-v1
   & $pio run -e esp32doit-devkit-v1 -t upload
   ```

Lệnh đầu với `run` biên dịch chương trình. Lệnh có `-t upload` nạp firmware vào ESP32. Bạn cũng có thể chọn **Upload** trong **PlatformIO → Project Tasks → esp32doit-devkit-v1**. [Tài liệu lệnh pio run](https://docs.platformio.org/en/stable/core/userguide/cmd_run.html)

Nếu cần chọn cổng COM, liệt kê các thiết bị và thay `COM5` bằng cổng của ESP32.

```powershell
& $pio device list
& $pio run -e esp32doit-devkit-v1 -t upload --upload-port COM5
& $pio device monitor --port COM5 --baud 115200
```

Serial Monitor giúp xem thông báo khi ESP32 khởi động. Đóng Serial Monitor trước khi dùng lại cổng COM để nạp firmware. [Liệt kê cổng COM](https://docs.platformio.org/en/stable/core/userguide/device/cmd_list.html) · [Serial Monitor](https://docs.platformio.org/en/stable/core/userguide/device/cmd_monitor.html)

## 5. Kết nối ESP32 và chạy giao diện

1. Cấp nguồn cho ESP32, rồi kết nối máy tính vào Wi‑Fi **SmartParking-ESP32** hoặc tên mạng bạn đã đặt. Windows có thể báo **Không có Internet** vì đây là mạng nội bộ của ESP32.
2. Mở PowerShell tại thư mục gốc của bản clone. Nếu terminal hiện tại đang ở `parking_car` sau bước nạp, chạy `Set-Location ..` để quay về thư mục gốc. Kích hoạt môi trường rồi chạy ứng dụng.

   ```powershell
   & ".\.venv\Scripts\Activate.ps1"
   python ".\giao diện\main_bw.py"
   ```

   Ví dụ với đường dẫn trên máy của mình.

   ```powershell
   Set-Location "D:\code\PJR KTLT"
   & ".\.venv\Scripts\Activate.ps1"
   python ".\giao diện\main_bw.py"
   ```

3. Kiểm tra trạng thái ESP32 trên giao diện. Bấm **Kết nối** nếu ứng dụng chưa kết nối, rồi bấm **Bật camera** để nhận diện. `CAM_SOURCE` trong `main_bw.py` chọn camera, mặc định là `0`.
4. Thử một lượt xe. Kiểm tra giao diện đọc biển số, ESP32 xác nhận xe qua cổng và bảng lịch sử có thêm lượt xe. Cảm biến tại ô đỗ cập nhật vị trí A1–A4.

Lịch sử gửi xe được lưu trong `giao diện/lich_su_gui_xe.csv`.
