"""Điều phối cổng ESP32, thao tác gửi xe và lịch sử."""

import time

from PyQt5.QtCore import QObject, QTimer
from PyQt5.QtNetwork import QHostAddress, QUdpSocket
from PyQt5.QtWidgets import QMessageBox

from esp_wifi import ESP_HOST, ESP_PORT, EspLink
from parking_automation import ParkingAutomation
from parking_logic import ParkingError, ParkingLot, clean_plate, money

PLATE_COOLDOWN = 5
STYLE_ESP_OFF = ("font-size:15px;font-weight:bold;border:2px solid black;border-radius:4px;"
                 "padding:6px 14px;background-color:white;color:black;")
STYLE_ESP_ON = ("font-size:15px;font-weight:bold;border:2px solid black;border-radius:4px;"
                "padding:6px 14px;background-color:black;color:white;")


class ParkingController(QObject):
    def __init__(self, view, history_file, *, auto_connect, auto_start_camera, udp_port, legacy_history_file=None):
        super().__init__(view)
        self.view = view
        self.parking = ParkingLot(history_file, legacy_history_file)
        self.esp = EspLink(self)
        self.automation = ParkingAutomation(view.cam, self.esp, self.parking, view.cboType.currentText, self)
        self.auto_start_camera = auto_start_camera
        self.camera_auto_started = False
        self.plate_done = {}

        self.slot_timer = QTimer(self)
        self.slot_timer.setSingleShot(True)
        self.slot_timer.setInterval(250)
        self.slot_timer.timeout.connect(self.confirm_parking_slot)
        self.close_timer = QTimer(self)
        self.close_timer.setSingleShot(True)
        self.close_timer.timeout.connect(self.close_barrier)

        self.udp = None
        if udp_port:
            socket = QUdpSocket(self)
            if socket.bind(QHostAddress.LocalHost, udp_port):
                self.udp = socket
                socket.readyRead.connect(self.on_udp)
                view.log(f"Sẵn sàng nhận biển số qua UDP 127.0.0.1:{udp_port}")
            else:
                socket.deleteLater()
                view.log(f"Không mở được cổng UDP {udp_port}.")

        self.automation.plate_read.connect(view.show_camera_plate)
        self.automation.notice.connect(view.show_result)
        self.automation.problem.connect(lambda title, text: view.report(title, text, auto=True))
        self.automation.trip_started.connect(view.show_trip_started)
        self.automation.trip_completed.connect(self.on_trip_completed)
        self.automation.finished.connect(view.close)
        self.esp.status.connect(self.on_esp_status)
        self.esp.line.connect(self.on_esp_line)

        view.btnConnect.clicked.connect(self.toggle_esp)
        view.txtPlate.returnPressed.connect(self.confirm_plate)
        view.btnIn.clicked.connect(lambda: self.confirm_plate("IN"))
        view.btnOut.clicked.connect(lambda: self.confirm_plate("OUT"))
        view.btnOpenBarrier.clicked.connect(self.open_barrier)
        view.btnCloseBarrier.clicked.connect(self.close_barrier)
        for name, button in view.slot_buttons.items():
            button.clicked.connect(lambda _=False, slot=name: self.chon_o(slot))

        self.load_history()
        if auto_connect:
            QTimer.singleShot(600, self.auto_connect)

    def shutdown(self):
        self.slot_timer.stop()
        self.close_timer.stop()
        self.esp.disconnect()
        return self.automation.shutdown()

    def start_auto_camera(self):
        if not self.view.closing and self.esp.connected and self.view.cam.cap is None:
            self.view.cam.start()

    def on_trip_completed(self, trip):
        self.view.last_camera_trip_plate = trip.plate
        self.view.lblBarrierStatus.setText("Barrier: Đã đóng")
        self.view.log(f"ESP32 xác nhận {trip.plate} đã qua cổng.")
        if trip.lane == "IN":
            self.xe_vao(trip.plate, auto=True, operate_barrier=False, vehicle_type=trip.vehicle_type)
        else:
            self.xe_ra(trip.plate, auto=True, operate_barrier=False)

    def on_udp(self):
        while self.udp.hasPendingDatagrams():
            data, _, _ = self.udp.readDatagram(self.udp.pendingDatagramSize())
            for line in bytes(data).decode(errors="ignore").splitlines():
                if line.strip():
                    self.handle_plate(line, "UDP")

    def handle_plate(self, raw, source):
        """Display a plate received over UDP or from ESP32."""
        if self.automation.pending_trip:
            return
        plate = clean_plate(raw)
        if len(plate) < 5:
            self.view.log(f"Bỏ qua biển số không hợp lệ từ {source}: {raw.strip()!r}")
            return
        now = time.monotonic()
        last_seen = self.plate_done.get(plate)
        if last_seen is not None and now - last_seen < PLATE_COOLDOWN:
            return
        self.plate_done[plate] = now
        self.view.lblPlate.setText(f"Biển số: {plate}")
        self.view.lblSource.setText(f"Nhận từ {source}")
        self.view.txtPlate.setText(plate)

    def confirm_plate(self, lane=None):
        if self.automation.pending_trip:
            self.view.show_result("Xe đang qua barrier. Lượt xe sẽ tự lưu.")
            return
        plate = clean_plate(self.view.txtPlate.text())
        if len(plate) < 5:
            if lane:
                self.view.report("Thiếu biển số", "Hãy nhập biển số xe.", auto=False)
            return

        if self.esp.connected:
            self.automation.request_trip(plate, lane)
        elif lane == "OUT" or (lane is None and self.parking.find_by_plate(plate)):
            self.xe_ra(plate, auto=lane is None)
        else:
            self.xe_vao(plate, auto=lane is None)

    def auto_connect(self):
        self.esp.connect_to(ESP_HOST, ESP_PORT)

    def toggle_esp(self):
        if self.esp.busy:
            self.esp.disconnect()
        else:
            self.auto_connect()

    def on_esp_status(self, text, connected):
        self.close_timer.stop()
        if connected:
            self.view.lblEspStatus.setText(f"Đã kết nối ({self.esp.host})")
        elif self.esp.busy:
            self.view.lblEspStatus.setText("Đang kết nối…")
        else:
            self.view.lblEspStatus.setText("Chưa kết nối")
        self.view.lblEspStatus.setStyleSheet(STYLE_ESP_ON if connected else STYLE_ESP_OFF)
        self.view.btnConnect.setText("Ngắt kết nối" if self.esp.busy else "Kết nối")
        self.view.log("ESP32: " + text)
        if connected:
            self.view.lblBarrierStatus.setText("Barrier: Đang đọc trạng thái")
            self.esp.send("STATUS")
            if self.auto_start_camera and not self.camera_auto_started:
                self.camera_auto_started = True
                QTimer.singleShot(0, self.start_auto_camera)
        else:
            self.parking.reset_sensor_state()
            self.slot_timer.stop()
            self.automation.set_lane(None)
            self.view.lblBarrierStatus.setText("Barrier: Chưa kết nối")
        self.view.refresh()

    def on_esp_line(self, text):
        parts = text.split()
        if text in ("GATE OPEN", "GATE CLOSED", "OK OPEN", "OK CLOSE"):
            action = "mở" if text.endswith(" OPEN") else "đóng"
            self.view.lblBarrierStatus.setText(f"Barrier: Đã {action}")
            if text.startswith("OK "):
                self.view.log(f"ESP32 xác nhận đã {action} barrier")
        elif len(parts) >= 2 and parts[0] == "PLATE":
            self.handle_plate("".join(parts[1:]), "ESP32")
        elif len(parts) == 2 and parts[0] == "LANE" and parts[1] in ("IN", "OUT", "NONE"):
            if parts[1] != "NONE" and parts[1] != self.automation.lane:
                self.view.last_camera_trip_plate = ""
            self.automation.on_lane_report(parts[1])
        elif parts and parts[0] == "AUTO":
            self.automation.on_auto_reply(parts)
        elif text == "ERR CLOSE":
            self.view.lblBarrierStatus.setText("Barrier: Đang mở")
            self.view.show_result("Cảm biến cổng đang báo có xe. ESP32 chưa đóng barrier.")
        elif text == "IN":
            self.view.log("Cảm biến cổng vào: có xe đến.")
        elif text == "OUT":
            self.view.log("Cảm biến cổng ra: có xe đến.")
        elif len(parts) == 3 and parts[0] == "SLOT" and parts[2] in ("0", "1"):
            name = f"A{parts[1]}"
            if name in self.parking.slots:
                self.update_slot_sensor(name, parts[2] == "1")
        else:
            self.view.log("ESP32: " + text)

    def update_slot_sensor(self, name, occupied):
        changed, history_changed = self.parking.update_sensor(
            name, occupied, entry_in_progress=self.automation.entry_in_progress
        )
        if not changed:
            return
        self.view.log(f"Cảm biến {name}: {'có xe' if occupied else 'trống'}")
        if history_changed:
            self.save_history()
        if occupied and name in self.parking.newly_occupied_slots:
            self.slot_timer.start()
        self.view.refresh()

    def confirm_parking_slot(self):
        if self.automation.entry_in_progress:
            return  # Xe qua barrier xong thì mới có lượt vào để gán ô.
        record, ambiguous = self.parking.confirm_slot(self.esp.connected)
        if ambiguous:
            self.view.log("IR đã cập nhật sơ đồ. Chưa xác định được biển số tương ứng với từng ô.")
        if record:
            self.save_history()
            message = f"{record['plate']} đã đỗ tại ô {record['slot']}"
            self.view.log(message)
            self.view.show_result(message)
            self.view.refresh()

    def save_history(self):
        try:
            self.parking.save_history()
        except OSError as error:
            QMessageBox.warning(self.view, "Không lưu được",
                                f"Không ghi được file lịch sử:\n{error}\n"
                                "(Nếu đang mở bằng Excel, hãy đóng lại.)")

    def load_history(self):
        try:
            self.parking.load_history()
        except (OSError, ValueError, KeyError) as error:
            self.view.log(f"Không đọc được lịch sử: {error}")

    def xe_vao(self, plate=None, auto=False, operate_barrier=True, vehicle_type=None):
        if self.automation.pending_trip:
            return self.view.report("Đang xử lý", "Đang chờ một xe qua barrier.", auto)
        plate = (plate or self.view.txtPlate.text()).strip().upper()
        try:
            record = self.parking.record_entry(
                plate, vehicle_type or self.view.cboType.currentText(),
                connected=self.esp.connected, require_space=operate_barrier,
            )
        except ParkingError as error:
            return self.view.report(error.title, str(error), auto)

        self.view.txtPlate.clear()
        self.save_history()
        message = f"XE VÀO: {plate} ({record['type']}) · Chờ xe đỗ vào ô"
        self.view.log(("[Tự động] " if auto else "") + message)
        self.view.show_result(message)
        self.view.refresh()
        if self.parking.newly_occupied_slots:
            self.slot_timer.start()
        if operate_barrier:
            self.open_barrier()

    def xe_ra(self, plate=None, auto=False, operate_barrier=True):
        if self.automation.pending_trip:
            return self.view.report("Đang xử lý", "Đang chờ một xe qua barrier.", auto)
        plate = (plate or self.view.txtPlate.text()).strip().upper()
        try:
            record, hours = self.parking.record_exit(plate)
        except ParkingError as error:
            return self.view.report(error.title, str(error), auto)

        self.view.txtPlate.clear()
        self.save_history()
        message = f"XE RA: {record['plate']} · {hours} giờ · phí {money(record['fee'])}"
        self.view.log(("[Tự động] " if auto else "") + message)
        self.view.show_result(message)
        self.view.refresh()
        if operate_barrier:
            self.open_barrier()
        if not auto:
            QMessageBox.information(self.view, "Tính phí",
                                    f"Biển số: {record['plate']}\nLoại xe: {record['type']}\n"
                                    f"Thời gian: {hours} giờ\nPhí: {money(record['fee'])}")

    def chon_o(self, name):
        occupied = self.parking.sensors.get(name) if self.esp.connected else None
        if occupied is None:
            self.view.show_result(f"Chưa có tín hiệu IR cho ô {name}")
            return
        self.view.show_result(f"Ô {name}: {'Có xe' if occupied else 'Trống'}")
        rec = self.parking.slots[name] if occupied else None
        if rec:
            self.view.txtPlate.setText(rec["plate"])
            self.view.cboType.setCurrentText(rec["type"])

    def open_barrier(self):
        if self.automation.pending_trip:
            self.view.show_result("Barrier đang xử lý lượt xe.")
            return
        if self.automation.lane:
            self.automation.wait_clear = True
        if self.send_barrier_command("OPEN", "mở") and not self.esp.connected:
            self.close_timer.start(5000)

    def close_barrier(self):
        self.close_timer.stop()
        self.send_barrier_command("CLOSE", "đóng")

    def send_barrier_command(self, command, action):
        if not self.esp.connected:
            self.view.lblBarrierStatus.setText(f"Barrier: Đã {action} (mô phỏng)")
            self.view.log(f"{action.capitalize()} barrier (mô phỏng, chưa nối ESP32)")
        elif self.esp.send(command):
            self.view.lblBarrierStatus.setText(f"Barrier: Đang {action}")
            self.view.log(f"Đã gửi lệnh {action} barrier")
        else:
            return False
        return True
