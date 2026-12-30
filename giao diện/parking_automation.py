"""Điều phối camera, nhận diện biển số và lượt qua cổng ESP32."""

import re
import secrets
from time import monotonic
from dataclasses import dataclass

from PyQt5.QtCore import QObject, QThread, QTimer, pyqtSignal, pyqtSlot

from parking_logic import clean_plate
from plate_camera import PlateWorker


PLATE_MIN_SCORE = 0.60
PLATE_CONFIRM_SECONDS = 8
PLATE_FORMAT = re.compile(r"[0-9]{2}[A-Z][A-Z0-9]{0,2}[0-9]{4,5}")


@dataclass(frozen=True)
class AutoTrip:
    token: str
    lane: str
    plate: str
    vehicle_type: str


class ParkingAutomation(QObject):
    plate_requested = pyqtSignal(int, object)
    plate_read = pyqtSignal(str, float, bool, object)
    notice = pyqtSignal(str)
    problem = pyqtSignal(str, str)
    trip_started = pyqtSignal(object)
    trip_completed = pyqtSignal(object)
    finished = pyqtSignal()

    def __init__(self, camera, esp, parking, vehicle_type, parent=None):
        super().__init__(parent)
        self.camera = camera
        self.esp = esp
        self.parking = parking
        self.vehicle_type = vehicle_type
        self.pending_trip = None
        self.lane = None
        self.session = 0
        self.candidate = None
        self.last_frame = None
        self.reading = False
        self.wait_clear = False
        self.scan_failed = False
        self.closing = False

        self.thread = QThread(self)
        self.worker = PlateWorker()
        self.worker.moveToThread(self.thread)
        self.plate_requested.connect(self.worker.recognize)
        self.worker.completed.connect(self.on_camera_plate)
        self.thread.finished.connect(self.worker.deleteLater)
        self.thread.finished.connect(self.finished)
        self.thread.start()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.scan_frame)
        self.timer.start(600)
        self.camera.active_changed.connect(self.on_camera_activity)

    @property
    def entry_in_progress(self):
        return self.pending_trip is not None and self.pending_trip.lane == "IN"

    def on_camera_activity(self, _active):
        self.session += 1
        self.candidate = None
        self.last_frame = None
        self.scan_failed = False

    def set_lane(self, lane):
        if lane == self.lane:
            return
        self.lane = lane
        self.session += 1
        self.candidate = None
        self.last_frame = self.camera.last_frame
        if lane and not self.pending_trip and not self.wait_clear:
            direction = "vào" if lane == "IN" else "ra"
            self.notice.emit(f"Xe ở làn {direction}. Đang chờ đọc biển số.")

    def on_lane_report(self, lane):
        if lane == "NONE":
            self.wait_clear = False
            self.set_lane(None)
        else:
            self.set_lane(lane)

    def scan_frame(self):
        frame = self.camera.last_frame
        if (self.closing or self.scan_failed or self.reading
                or frame is None or frame is self.last_frame):
            return
        self.last_frame = frame
        self.reading = True
        self.plate_requested.emit(self.session, frame.copy())

    @pyqtSlot(int, str, float, object, str)
    def on_camera_plate(self, session, raw, score, crop, error):
        self.reading = False
        if self.closing or session != self.session or self.camera.cap is None:
            return
        if error:
            self.scan_failed = True
            self.problem.emit("Lỗi nhận diện", f"{error}. Có thể nhập biển số bằng tay.")
            return

        plate = clean_plate(raw)
        valid = score >= PLATE_MIN_SCORE and PLATE_FORMAT.fullmatch(plate) is not None
        self.plate_read.emit(plate, score, valid, crop)
        if not self.esp.connected or not self.lane or self.pending_trip or self.wait_clear:
            return
        if not valid:
            return
        now = monotonic()
        previous = self.candidate
        self.candidate = (plate, now)
        if previous is not None and previous[0] == plate and now - previous[1] <= PLATE_CONFIRM_SECONDS:
            self.request_trip(plate)

    def request_trip(self, plate, lane=None):
        if not self.esp.connected:
            return
        if self.pending_trip:
            self.notice.emit(f"{self.pending_trip.plate} đang qua barrier. Lượt xe sẽ tự lưu.")
            return
        if not self.lane or self.wait_clear or (lane is not None and lane != self.lane):
            self.notice.emit("Chưa có tín hiệu xe ở làn yêu cầu. Hãy đưa xe đến cảm biến.")
            return
        record = self.parking.find_by_plate(plate)
        if self.lane == "IN":
            if record:
                self.notice.emit(f"{plate} đã có trong bãi. Vui lòng kiểm tra biển số.")
                return
            if not self.parking.has_space_for_entry(self.esp.connected):
                self.notice.emit("Chưa xác nhận được ô trống. Vui lòng kiểm tra sơ đồ bãi xe.")
                return
        elif not record:
            self.notice.emit(f"Chưa tìm thấy lượt gửi của {plate}. Vui lòng kiểm tra biển số.")
            return

        trip = AutoTrip(secrets.token_hex(4), self.lane, plate, self.vehicle_type())
        self.pending_trip = trip
        if not self.esp.send(f"AUTO {trip.lane} {trip.token}"):
            self.pending_trip = None
            return
        self.trip_started.emit(trip)
        self.notice.emit(f"Đã đọc {plate}. Đang chờ ESP32 xác nhận.")

    def on_auto_reply(self, parts):
        trip = self.pending_trip
        if trip is None:
            return
        if parts == ["AUTO", "NONE"]:
            self.pending_trip = None
            self.parking.newly_occupied_slots.clear()
            self.wait_clear = True
            self.problem.emit("Kiểm tra lượt xe", f"ESP32 chưa có kết quả của {trip.plate}.")
            return
        if len(parts) != 4 or parts[2:] != [trip.lane, trip.token]:
            return

        result = parts[1]
        if result == "ACTIVE":
            self.notice.emit(f"Barrier đã mở cho {trip.plate}. Đang chờ xe qua.")
        elif result == "PASS":
            # Firmware sends PASS for this token after closing the barrier.
            self.pending_trip = None
            self.wait_clear = self.lane is not None
            self.trip_completed.emit(trip)
        elif result in ("CANCEL", "REJECT"):
            self.pending_trip = None
            self.candidate = None
            self.wait_clear = result == "CANCEL" and self.lane is not None
            self.parking.newly_occupied_slots.clear()
            self.notice.emit(f"Chưa xác nhận xe {trip.plate} qua cổng. Có thể xử lý bằng tay.")

    def shutdown(self):
        self.closing = True
        self.timer.stop()
        if self.thread.isRunning():
            self.thread.quit()
            return True
        return False
