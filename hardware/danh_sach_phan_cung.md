# Danh sách phần cứng SmartParking

Danh sách dành cho mô hình bãi xe **4 chỗ A1–A4** và **một barrier** dùng chung cho xe vào và xe ra.

## Thiết bị chính

| Thiết bị | Số lượng | Công dụng |
| --- | ---: | --- |
| ESP32 DevKit V1 | 1 | Đọc cảm biến và RFID, điều khiển servo, cập nhật LCD và phát Wi‑Fi để kết nối với giao diện. |
| Module cảm biến hồng ngoại phát hiện vật cản có chân OUT | 6 | Hai cảm biến đặt trước và sau barrier để nhận biết xe qua cổng. Bốn cảm biến còn lại theo dõi xe ở các ô A1–A4. |
| Servo MG90S | 1 | Nâng và hạ thanh chắn barrier. Dây tín hiệu nối GPIO32 theo firmware. |
| Màn hình LCD 1602 kèm module I²C | 1 bộ | Hiển thị trạng thái bãi xe và thông báo. Firmware hiện dùng địa chỉ I²C `0x27`. |
| Đầu đọc RFID RC522 (MFRC522) | 1 | Đọc thẻ trong chế độ RFID của firmware. |
| Thẻ hoặc móc khóa RFID tương thích RC522 | Từ 1 | Dùng để thử chức năng RFID. Chuẩn bị thêm thẻ nếu muốn thử nhiều xe. |
| Camera tích hợp hoặc webcam USB ( dùng cam máy tính) | 1 | Cung cấp ảnh biển số cho giao diện trên máy tính. |
| Máy tính có thể kết nối Wi‑Fi | 1 | Chạy giao diện, nhận diện biển số và lưu lịch sử. |

## Vật tư lắp ráp

| Vật tư | Số lượng | Công dụng |
| --- | ---: | --- |
| Breadboard | 1 hoặc nhiều hơn tùy bố trí | Lắp thử và chia các điểm nối. |
| Dây jumper Dupont | 1 bộ | Nối các chân tín hiệu và nguồn. Chọn đầu đực hoặc cái theo chân của module và breadboard. |
| Cáp USB truyền dữ liệu phù hợp với ESP32 | 1 | Nạp firmware từ máy tính qua USB. |
| Bộ nguồn phù hợp với các module và servo ( cắm trực tiếp vào máy tính hoặc dùng sạc dp) | Theo cách cấp nguồn | Cấp nguồn cho mô hình theo thông số của linh kiện bạn dùng. |
| Khung barrier, tay chắn và đế mô hình | 1 bộ | Gắn servo, bố trí làn xe và bốn ô đỗ. |
| Xe mô hình hoặc vật thử có gắn biển số | Từ 1 | Kiểm tra camera, cảm biến và quy trình xe vào/ra. |

Xem [bảng chân GPIO trong README](../readme.md#kết-nối-phần-cứng), [khai báo phần cứng trong firmware](../parking_car/src/main.cpp) và [cấu hình bo mạch PlatformIO](../parking_car/platformio.ini).

## Sơ đồ đấu dây trên breadboard

Sơ đồ giả định ESP32 được cấp nguồn qua USB. Breadboard có **hai thanh dương riêng** và **mass chung**. Nếu breadboard chỉ có một cặp thanh nguồn, dùng một nhóm lỗ riêng cho nguồn phụ hoặc đấu nguồn servo qua đầu nối riêng.

```text
Máy tính ── cáp USB ── ESP32

ESP32 3V3 ──────────── thanh (+) 3,3 V ───── RC522 3.3V
                                          └─ VCC của IR loại hỗ trợ 3,3 V

Nguồn DC phụ (+) ───── thanh (+) nguồn phụ ── VCC servo MG90S
                                           └─ VCC LCD nếu cùng mức điện áp

Nguồn DC phụ (−) ─┐
ESP32 GND ────────┼── thanh (−) GND chung ─── GND servo, LCD, RC522 và 6 IR
                  └───────────────────────── GND bộ chuyển mức I²C nếu dùng
```

- **GND** là mass chung. Nối `GND` của ESP32 và cực âm nguồn DC phụ vào thanh `−`. Các module đều lấy GND từ thanh này. Nếu dùng hai thanh `−` riêng trên breadboard, nối hai thanh đó với nhau.
- **VCC** là chân cấp nguồn dương của module. Chọn thanh `+` theo điện áp của module. Giữ thanh `+` **3,3 V** và thanh `+` **nguồn phụ** tách riêng. Nguồn phụ cấp cho servo theo thông số của servo thực tế. TowerPro công bố điện áp hoạt động 4,8 V cho MG90S. LCD chỉ dùng chung thanh dương với servo khi cả hai module hỗ trợ cùng điện áp. [Thông số MG90S](https://towerpro.com.tw/product/mg90s-3/) · [Datasheet ESP32](https://www.espressif.com/sites/default/files/documentation/esp32_datasheet_en.pdf)
- **GPIO** đi vào nhóm lỗ tín hiệu ở giữa breadboard. Ví dụ, cắm dây từ GPIO32 vào `12a` và dây `SIG` của servo vào `12b` nếu hai lỗ đó cùng nhóm thông điện. Nếu thanh nguồn bị ngắt ở giữa, kiểm tra thông mạch và chỉ nối các đoạn dành cho cùng một mức điện áp.

### Servo barrier và cảm biến IR

| Thiết bị | Chân hoặc dây tín hiệu | Nối với ESP32 |
| --- | --- | --- |
| Servo MG90S | SIG, thường cam hoặc vàng | GPIO32 |
| IR ngoài barrier | OUT | GPIO17 |
| IR trong barrier | OUT | GPIO16 |
| IR ô A1 | OUT | GPIO25 |
| IR ô A2 | OUT | GPIO26 |
| IR ô A3 | OUT | GPIO27 |
| IR ô A4 | OUT | GPIO14 |

Dây đỏ của servo thường là **VCC** và dây nâu hoặc đen thường là **GND**. Đối chiếu thứ tự dây trên servo trước khi cắm. Với cảm biến IR hỗ trợ 3,3 V, nối `VCC → thanh (+) 3,3 V` và `GND → thanh (−)`. Nếu cảm biến cần 5 V, cấp từ nguồn 5 V phù hợp và dùng bộ chuyển mức trên đường `OUT` nếu tín hiệu ra lên 5 V. Firmware đang đọc mức `LOW` khi phát hiện vật. [Khai báo GPIO và IR_ACTIVE](../parking_car/src/main.cpp#L10-L29) · [Datasheet ESP32](https://www.espressif.com/sites/default/files/documentation/esp32_datasheet_en.pdf)

### Đầu đọc RFID RC522

| Chân trên RC522 | Nối tới |
| --- | --- |
| `3.3V` | Thanh `+` 3,3 V |
| `GND` | Thanh `−` GND chung |
| `SDA/SS` | GPIO5 |
| `SCK` | GPIO18 |
| `MOSI` | GPIO23 |
| `MISO` | GPIO19 |
| `RST` | GPIO4 |
| `IRQ` | Để trống |

Trong chế độ SPI của dự án, chân ghi `SDA` trên nhiều module RC522 là chân chọn thiết bị `SS`. [Khai báo SPI trong firmware](../parking_car/src/main.cpp#L20-L24) · [Datasheet MFRC522](https://www.nxp.com/docs/en/data-sheet/MFRC522.pdf)

### LCD 1602 I²C

| Chân trên LCD | Nối tới |
| --- | --- |
| `GND` | Thanh `−` GND chung |
| `VCC` | Thanh `+` có điện áp phù hợp với LCD và module I²C |
| `SDA` | GPIO21 |
| `SCL` | GPIO22 |

Hai đường SDA/SCL chỉ nối trực tiếp khi mức tín hiệu của module tương thích 3,3 V. Với LCD dùng 5 V có SDA/SCL kéo lên 5 V, đặt **bộ chuyển mức I²C hai chiều** giữa ESP32 và LCD. Phía mức thấp nối `3V3`, GPIO21 và GPIO22. Phía mức cao nối `5 V`, SDA và SCL của LCD. GND của bộ chuyển mức nối thanh `−` chung. [Khai báo I²C trong firmware](../parking_car/src/main.cpp#L25-L26) · [Tài liệu bộ chuyển mức I²C của TI](https://www.ti.com/product/PCA9306)
