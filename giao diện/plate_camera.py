"""Chạy bộ đọc biển số trong luồng xử lý riêng của giao diện."""

import sys
from pathlib import Path

from PyQt5.QtCore import QObject, pyqtSignal, pyqtSlot


class PlateWorker(QObject):
    completed = pyqtSignal(int, str, float, object, str)

    def __init__(self):
        super().__init__()
        self.recognizer = None

    @pyqtSlot(int, object)
    def recognize(self, session, frame):
        try:
            if self.recognizer is None:
                if not getattr(sys, "frozen", False):
                    vision_dir = str(Path(__file__).resolve().parent.parent / "computer vision")
                    if vision_dir not in sys.path:
                        sys.path.insert(0, vision_dir)
                from reference_plate_recognizer import ReferencePlateRecognizer

                self.recognizer = ReferencePlateRecognizer()
            plate, score, crop = self.recognizer.recognize_with_crop(frame)
        except Exception as error:
            self.completed.emit(session, "", 0.0, None, str(error) or type(error).__name__)
        else:
            self.completed.emit(session, plate or "", float(score or 0.0), crop, "")
