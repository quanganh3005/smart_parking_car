"""Camera capture and preview for the parking window."""

import os

from PyQt5.QtCore import QObject, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QImage, QPixmap
from PyQt5.QtWidgets import QMessageBox, QSizePolicy

try:
    import cv2
except ImportError:
    cv2 = None


class CameraLane(QObject):
    """Camera: nút bật/tắt + khung hiển thị hình (hình phóng ra lấp kín khung)."""

    active_changed = pyqtSignal(bool)

    def __init__(self, parent, source, view_label, button):
        super().__init__(parent)
        self.parent_widget = parent
        self.source = source
        self.view = view_label
        self.button = button
        self.cap = None
        self.last_frame = None

        self.view.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.view.setAlignment(Qt.AlignCenter)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_frame)
        self.button.clicked.connect(self.toggle)

    def toggle(self):
        if self.cap is None:
            self.start()
        else:
            self.stop()

    def start(self):
        if cv2 is None:
            QMessageBox.warning(self.parent_widget, "Thiếu OpenCV",
                                "Hãy cài OpenCV bằng lệnh:\n pip install opencv-python")
            return
        backend = cv2.CAP_DSHOW if os.name == "nt" else cv2.CAP_ANY
        cap = cv2.VideoCapture(self.source, backend)
        if not cap.isOpened():
            cap.release()
            QMessageBox.warning(self.parent_widget, "Không mở được camera",
                                f"Không mở được camera '{self.source}'.\n"
                                "Kiểm tra camera đã cắm chưa, hoặc đổi số camera "
                                "ở đầu file (CAM_SOURCE).")
            return
        self.cap = cap
        self.button.setText("Tắt camera")
        self.timer.start(30)
        self.active_changed.emit(True)

    def stop(self):
        was_active = self.cap is not None
        self.timer.stop()
        if self.cap is not None:
            self.cap.release()
            self.cap = None
        self.last_frame = None
        self.view.setPixmap(QPixmap())
        self.view.setText("Chưa bật camera")
        self.button.setText("Bật camera")
        if was_active:
            self.active_changed.emit(False)

    def update_frame(self):
        ok, frame = self.cap.read()
        if not ok:
            self.last_frame = None
            return
        self.last_frame = frame
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        h, w, ch = rgb.shape
        image = QImage(rgb.data, w, h, ch * w, QImage.Format_RGB888).copy()

        # phóng hình ra cho lấp kín khung rồi cắt phần thừa ở giữa (không còn viền đen)
        target = self.view.contentsRect().size()
        pm = QPixmap.fromImage(image).scaled(
            target, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        x = (pm.width() - target.width()) // 2
        y = (pm.height() - target.height()) // 2
        self.view.setPixmap(pm.copy(x, y, target.width(), target.height()))
