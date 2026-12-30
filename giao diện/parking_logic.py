"""Lượt xe, vị trí xác nhận qua IR, tính phí và lịch sử gửi xe."""

import csv
import math
import re
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile


TIME_FMT = "%H:%M:%S %d/%m/%Y"
CSV_FIELDS = ["stt", "plate", "type", "slot", "time_in", "time_out", "fee", "slot_source"]
PRICE_PER_HOUR = {"Ô tô": 20000, "Xe máy": 5000, "Xe tải": 40000}
SLOT_NAMES = ("A1", "A2", "A3", "A4")


def money(value):
    return f"{value:,}đ".replace(",", ".")


def clean_plate(text):
    """'99-E1 222.68' -> '99E122268'."""
    return re.sub(r"[^A-Z0-9]", "", text.upper())


class ParkingError(ValueError):
    def __init__(self, title, message):
        super().__init__(message)
        self.title = title


class ParkingLot:
    def __init__(self, history_file, legacy_history_file=None):
        self.history_file = Path(history_file)
        self.legacy_history_file = Path(legacy_history_file) if legacy_history_file else None
        self.records = []
        self.slots = dict.fromkeys(SLOT_NAMES)
        self.sensors = {}
        self.newly_occupied_slots = set()

    def find_by_plate(self, plate):
        plate = clean_plate(plate)
        for record in self.records:
            if record["time_out"] is None and clean_plate(record["plate"]) == plate:
                return record
        return None

    def waiting_for_slot(self):
        return [rec for rec in self.records if rec["time_out"] is None and not rec["slot"]]

    def has_space_for_entry(self, connected):
        if connected:
            free = sum(self.sensors.get(name) is False for name in SLOT_NAMES)
            return free > len(self.waiting_for_slot())
        return sum(rec["time_out"] is None for rec in self.records) < len(SLOT_NAMES)

    def record_entry(self, plate, vehicle_type, *, connected, require_space):
        if not plate:
            raise ParkingError("Thiếu biển số", "Hãy nhập biển số xe.")
        if self.find_by_plate(plate):
            raise ParkingError("Trùng biển số", "Xe này đang ở trong bãi.")
        if require_space and not self.has_space_for_entry(connected):
            raise ParkingError("Chưa có chỗ", "Chưa xác nhận được ô trống.")
        record = {
            "stt": max((rec["stt"] for rec in self.records), default=0) + 1,
            "plate": plate,
            "type": vehicle_type,
            "slot": "",
            "slot_source": "",
            "time_in": datetime.now(),
            "time_out": None,
            "fee": None,
        }
        self.records.append(record)
        return record

    def record_exit(self, plate):
        record = self.find_by_plate(plate)
        if not record:
            raise ParkingError("Không tìm thấy", "Nhập đúng biển số xe đang trong bãi, hoặc bấm vào ô đang có xe.")
        record["time_out"] = datetime.now()
        minutes = (record["time_out"] - record["time_in"]).total_seconds() / 60
        hours = max(1, math.ceil(minutes / 60))
        record["fee"] = hours * PRICE_PER_HOUR[record["type"]]
        if self.slots.get(record["slot"]) is record:
            self.slots[record["slot"]] = None
        return record, hours

    def reset_sensor_state(self):
        self.sensors.clear()
        self.newly_occupied_slots.clear()

    def update_sensor(self, name, occupied, *, entry_in_progress):
        """Return whether the sensor and a stored slot assignment changed."""
        previous = self.sensors.get(name)
        if previous == occupied:
            return False, False
        self.sensors[name] = occupied

        history_changed = False
        if not occupied:
            self.newly_occupied_slots.discard(name)
            record = self.slots[name]
            if record:
                self.slots[name] = None
                record["slot_source"] = "last_ir"
                history_changed = True
        elif previous is False and (self.waiting_for_slot() or entry_in_progress):
            self.newly_occupied_slots.add(name)
        return True, history_changed

    def confirm_slot(self, connected):
        """Return the assigned record or an indication that the match is ambiguous."""
        slots = self.newly_occupied_slots.copy()
        self.newly_occupied_slots.clear()
        waiting = self.waiting_for_slot()
        if not connected or not slots or not waiting:
            return None, False
        if len(slots) != 1 or len(waiting) != 1:
            return None, True

        name = slots.pop()
        if self.sensors.get(name) is not True or self.slots[name] is not None:
            return None, False
        record = waiting[0]
        record["slot"] = name
        record["slot_source"] = "ir"
        self.slots[name] = record
        return record, False

    def save_history(self):
        self.history_file.parent.mkdir(parents=True, exist_ok=True)
        temp_path = None
        try:
            with NamedTemporaryFile(
                mode="w", newline="", encoding="utf-8-sig", delete=False,
                dir=self.history_file.parent, prefix=".lich_su_gui_xe-", suffix=".tmp",
            ) as file:
                temp_path = Path(file.name)
                writer = csv.DictWriter(file, fieldnames=CSV_FIELDS)
                writer.writeheader()
                for rec in self.records:
                    writer.writerow({
                        **rec,
                        "time_in": rec["time_in"].strftime(TIME_FMT),
                        "time_out": rec["time_out"].strftime(TIME_FMT) if rec["time_out"] else "",
                        "fee": rec["fee"] if rec["fee"] is not None else "",
                    })
            temp_path.replace(self.history_file)
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)

    def load_history(self):
        source = self.history_file if self.history_file.exists() else self.legacy_history_file
        if source is None or not source.is_file():
            return
        with source.open(newline="", encoding="utf-8-sig") as file:
            for row in csv.DictReader(file):
                record = {
                    "stt": int(row["stt"]),
                    "plate": row["plate"],
                    "type": row["type"],
                    "slot": row["slot"],
                    "time_in": datetime.strptime(row["time_in"], TIME_FMT),
                    "time_out": datetime.strptime(row["time_out"], TIME_FMT) if row["time_out"] else None,
                    "fee": int(row["fee"]) if row["fee"] else None,
                    "slot_source": row.get("slot_source") or "",
                }
                if record["time_out"] is None and record["slot_source"] not in ("ir", "last_ir"):
                    record["slot"] = ""
                self.records.append(record)
                slot = record["slot"]
                if (record["time_out"] is None and record["slot_source"] == "ir"
                        and slot in self.slots and self.slots[slot] is None):
                    self.slots[slot] = record

        if source != self.history_file:
            self.save_history()
