import os
import sys
from datetime import date, datetime
from pathlib import Path

# Windows: load the ONNX C++ runtime before Qt's bundled runtime DLLs.
try:
    import onnxruntime  # noqa: F401
except ImportError:
    pass  # PlateWorker reports inference errors, while manual control stays available.

from PyQt5 import uic
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QColor, QImage, QPixmap
from PyQt5.QtWidgets import QApplication, QHeaderView, QMessageBox, QTableWidgetItem, QWidget

from camera_lane import CameraLane
from parking_controller import ParkingController
from parking_logic import PRICE_PER_HOUR, SLOT_NAMES, TIME_FMT, money

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
HISTORY_NAME = "lich_su_gui_xe.csv"
if getattr(sys, "frozen", False):
    local_data = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    HISTORY_FILE = local_data / "SmartParking" / HISTORY_NAME
    LEGACY_HISTORY_FILE = Path(sys.executable).with_name(HISTORY_NAME)
else:
    HISTORY_FILE = Path(BASE_DIR) / HISTORY_NAME
    LEGACY_HISTORY_FILE = None
AUTO_CONNECT_ON_START = True
AUTO_START_CAMERA = True

# Số thứ tự camera trên máy: 0 = camera đầu tiên, 1 = camera thứ hai...
# Nếu dùng camera IP/RTSP, thay bằng chuỗi, ví dụ "rtsp://user:pass@192.168.1.10/stream1"
CAM_SOURCE = 0

PLATE_UDP_PORT = 5005        # cổng UDP nhận biển số từ chương trình khác trên máy này (0 = tắt)

STYLE_FREE = ("background-color:white;color:black;border:2px solid black;"
              "border-radius:4px;font-weight:bold;font-size:18px;")
STYLE_BUSY = ("background-color:black;color:white;border:2px solid black;"
              "border-radius:4px;font-weight:bold;font-size:18px;")


class ParkingApp(QWidget):
    def __init__(self):
        super().__init__()
        uic.loadUi(os.path.join(BASE_DIR, "parking_bw.ui"), self)

        self.closing = False
        self.camera_plate_in_field = ""
        self.last_camera_trip_plate = ""
        self.plate_capture = None
        self.lblPlateCapture.setFixedHeight(110)
        self.lblPlateCapture.setStyleSheet("border: 2px solid #d00000;")
        self.lblPlateCapture.hide()
        self.slot_buttons = {name: getattr(self, f"btn{name}") for name in SLOT_NAMES}
        self.tblParked.horizontalHeader().setSectionResizeMode(QHeaderView.Fixed)
        self.txtLog.setMaximumBlockCount(500)

        lines = [f"{kind} {money(price)}" for kind, price in PRICE_PER_HOUR.items()]
        self.lblPriceInfo.setText("Bảng giá / giờ:   " + "   |   ".join(lines)
                                  + "   (tính tròn giờ, tối thiểu 1 giờ)")

        self.cam = CameraLane(self, CAM_SOURCE, self.lblCamView, self.btnCamera)
        self.cam.active_changed.connect(self.on_camera_activity)
        self.controller = ParkingController(
            self, HISTORY_FILE, auto_connect=AUTO_CONNECT_ON_START,
            auto_start_camera=AUTO_START_CAMERA, udp_port=PLATE_UDP_PORT,
            legacy_history_file=LEGACY_HISTORY_FILE,
        )
        self.refresh()
        self.log("Khởi động hệ thống.")

    def log(self, text):
        self.txtLog.appendPlainText(f"[{datetime.now():%H:%M:%S}] {text}")

    def on_camera_activity(self, active):
        if active:
            self.lblSource.setText("Camera · Đang tìm biển số")
        else:
            self.lblSource.setText("Camera · Đã tắt")

    def show_camera_plate(self, plate, score, valid, crop):
        if self.controller.automation.pending_trip:
            return
        if not plate:
            self.lblSource.setText("Camera · Chưa đọc được biển số")
            return

        source_text = f"Camera · {score:.0%}" if valid else f"Camera · Cần kiểm tra {plate}"
        self.lblSource.setText(source_text)
        if valid:
            self.lblPlate.setText(f"Biển số: {plate}")
            if crop is not None:
                self.show_plate_capture(crop)

        current_plate = self.txtPlate.text().strip()
        camera_filled_field = current_plate == self.camera_plate_in_field and not self.txtPlate.isModified()
        if valid and plate != self.last_camera_trip_plate:
            self.last_camera_trip_plate = ""
            if not current_plate or camera_filled_field:
                self.txtPlate.setText(plate)
                self.camera_plate_in_field = plate
        elif not valid and camera_filled_field:
            self.txtPlate.clear()

    def show_trip_started(self, trip):
        self.camera_plate_in_field = trip.plate
        self.txtPlate.setText(trip.plate)
        self.lblPlate.setText(f"Biển số: {trip.plate}")

    def show_plate_capture(self, crop):
        rgb = crop[:, :, ::-1].copy()
        height, width = rgb.shape[:2]
        image = QImage(rgb.data, width, height, rgb.strides[0], QImage.Format_RGB888)
        self.plate_capture = QPixmap.fromImage(image)
        self.lblPlateCapture.show()
        self.fit_plate_capture()

    def fit_plate_capture(self):
        if self.plate_capture is None:
            return
        margins = self.layoutPlate.contentsMargins()
        width = self.plateBox.contentsRect().width() - margins.left() - margins.right() - 4
        height = self.lblPlateCapture.height() - 4
        if width > 0:
            self.lblPlateCapture.setPixmap(self.plate_capture.scaled(
                width, height, Qt.KeepAspectRatio, Qt.SmoothTransformation
            ))

    def show_result(self, text):
        self.lblResult.setText(text)

    def report(self, title, text, auto):
        """Báo lỗi: xe thao tác tay thì hiện hộp thoại, tự động thì chỉ ghi lên màn hình."""
        if auto:
            self.log(f"{title}: {text}")
            self.show_result(f"{title}: {text}")
        else:
            QMessageBox.warning(self, title, text)

    def refresh(self):
        busy = 0
        free = 0
        for name, btn in self.slot_buttons.items():
            rec = self.controller.parking.slots[name]
            occupied = self.controller.parking.sensors.get(name) if self.controller.esp.connected else None
            if occupied is None:
                label = "Chưa có tín hiệu IR"
            elif occupied:
                label = f"Có xe\n{rec['plate']}" if rec else "Có xe"
            else:
                label = "Trống"
            busy += int(occupied is True)
            free += int(occupied is False)
            btn.setText(f"{name}\n{label}")
            btn.setStyleSheet(STYLE_BUSY if occupied else STYLE_FREE)
        total = len(self.controller.parking.slots)

        today = date.today()
        n_in = sum(1 for r in self.controller.parking.records if r["time_in"].date() == today)
        outs = [r for r in self.controller.parking.records if r["time_out"] and r["time_out"].date() == today]
        revenue = sum(r["fee"] or 0 for r in outs)
        self.lblTotalVal.setText(str(total))
        known = self.controller.esp.connected and busy + free == total
        self.lblFreeVal.setText(str(free) if known else "—")
        self.lblBusyVal.setText(str(busy) if known else "—")
        self.lblInVal.setText(str(n_in))
        self.lblOutVal.setText(str(len(outs)))
        self.lblRevenueVal.setText(money(revenue))
        self.fill_table()

    ROW_BASE = 30      # chiều cao một dòng của bảng (px)
    # tỉ lệ độ rộng các cột: STT, Biển số, Loại xe, Vị trí, Giờ vào, Giờ ra, Phí
    COL_WEIGHTS = [0.5, 1.2, 0.9, 0.7, 1.7, 1.7, 1.1]

    def fill_table(self):
        """Bảng luôn được lấp đầy bằng các dòng kẻ ô, kể cả khi chưa có xe nào."""
        if not hasattr(self, "controller"):
            return
        tbl = self.tblParked
        view_h = tbl.viewport().height()
        capacity = max(3, view_h // self.ROW_BASE)
        n = len(self.controller.parking.records)
        total = max(n, capacity)
        row_h = max(self.ROW_BASE, view_h // capacity) if n <= capacity else self.ROW_BASE

        vh = tbl.verticalHeader()
        vh.setSectionResizeMode(QHeaderView.Fixed)
        vh.setDefaultSectionSize(row_h)
        tbl.setRowCount(total)

        for row in range(total):
            if row < n:
                r = self.controller.parking.records[row]
                slot = r["slot"] or ("—" if r["time_out"] else "Chờ ô đỗ")
                values = [str(r["stt"]), r["plate"], r["type"], slot,
                          r["time_in"].strftime(TIME_FMT),
                          r["time_out"].strftime(TIME_FMT) if r["time_out"] else "",
                          money(r["fee"]) if r["fee"] is not None else ""]
                color = QColor("#777777") if r["time_out"] else QColor("black")
                for col, text in enumerate(values):
                    item = QTableWidgetItem(text)
                    item.setForeground(color)
                    if col == 0:
                        item.setTextAlignment(Qt.AlignCenter)
                    tbl.setItem(row, col, item)
            else:
                for col in range(tbl.columnCount()):
                    item = QTableWidgetItem("")
                    item.setFlags(Qt.NoItemFlags)
                    tbl.setItem(row, col, item)

        width = tbl.viewport().width()
        unit = width / sum(self.COL_WEIGHTS)
        for col, weight in enumerate(self.COL_WEIGHTS):
            tbl.setColumnWidth(col, int(unit * weight))
        if n > capacity:
            tbl.scrollToBottom()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        QTimer.singleShot(0, self.fill_table)
        QTimer.singleShot(0, self.fit_plate_capture)

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self.fill_table)

    def closeEvent(self, event):
        if not self.closing:
            self.closing = True
            self.cam.stop()
        if self.controller.shutdown():
            event.ignore()
            return
        super().closeEvent(event)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = ParkingApp()
    window.show()
    sys.exit(app.exec_())
