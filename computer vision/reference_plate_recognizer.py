"""Đọc biển số bằng model tham khảo đã xuất ONNX."""

import math
import re
from pathlib import Path

from plate_characters import correct_hm_characters, normalize_ocr_plate
from plate_onnx import PlateOnnx
from reference_deskew import deskew
from reference_ocr import read_plate


PLATE_FORMAT = re.compile(r"[0-9]{2}[A-Z][A-Z0-9]{0,2}[0-9]{4,5}")
REVIEW_SCORE = 0.59


class ReferencePlateRecognizer:
    def __init__(self):
        vision_path = Path(__file__).resolve().parent
        weights = vision_path / "models"
        detector_path = weights / "LP_detector_nano_61.onnx"
        ocr_path = weights / "LP_ocr_nano_62.onnx"
        for path in (detector_path, ocr_path):
            if not path.is_file():
                raise FileNotFoundError(f"Thiếu model {path.name}")

        self.detector = PlateOnnx(detector_path)
        self.ocr = PlateOnnx(ocr_path)

    def recognize(self, frame):
        plate, score, _ = self.recognize_with_crop(frame)
        return plate, score

    def recognize_with_crop(self, frame):
        """Return the plate, OCR score, and image region used to read it."""
        if frame is None or frame.size == 0:
            return None, None, None

        height, width = frame.shape[:2]
        boxes = [box[:4] for box in self.detector.predict(frame, confidence=0.25)]
        preview = (None, None, None)
        for x1, y1, x2, y2 in self.plate_regions(boxes):
            crop_height = y2 - y1
            crop_width = x2 - x1
            if 2.5 * crop_height <= crop_width < 4 * crop_height:
                pad_x = 0.80 * crop_height
            elif crop_width >= 4 * crop_height:
                pad_x = 0.55 * crop_height
            else:
                pad_x = 0
            pad_y = crop_height * 0.10 if pad_x else 0
            left = max(0, math.floor(x1 - pad_x))
            right = min(width, math.ceil(x2 + pad_x))
            top = max(0, math.floor(y1 - pad_y))
            bottom = min(height, math.ceil(y2 + pad_y))
            if right <= left or bottom <= top:
                continue
            crop = frame[top:bottom, left:right]
            plate, score = self.read_crop(crop)
            if plate and score >= 0.60:
                return plate, score, crop.copy()
            if plate and (preview[1] is None or score > preview[1]):
                preview = plate, score, crop.copy()

        return preview

    @staticmethod
    def plate_regions(boxes):
        for index, (x1, y1, x2, y2) in enumerate(boxes):
            height = y2 - y1
            width = x2 - x1
            if height > 0 and width >= 1.5 * height:
                for left, top, right, bottom in boxes[index + 1:]:
                    other_height = bottom - top
                    other_width = right - left
                    if other_height <= 0 or other_width < 1.5 * other_height:
                        continue
                    shared_height = min(y2, bottom) - max(y1, top)
                    shared_width = min(x2, right) - max(x1, left)
                    if shared_height < 0.75 * max(height, other_height):
                        continue
                    left_edge, right_edge = min(x1, left), max(x2, right)
                    top_edge, bottom_edge = min(y1, top), max(y2, bottom)
                    # The detector can split a long plate into overlapping or adjacent boxes.
                    if (-0.15 * min(height, other_height) <= shared_width <= 0.50 * min(width, other_width)
                            and right_edge - left_edge >= 2.5 * (bottom_edge - top_edge)):
                        yield left_edge, top_edge, right_edge, bottom_edge
            yield x1, y1, x2, y2

    def read_crop(self, crop):
        candidates = {}
        preview = (None, None)
        long_plate = crop.shape[1] >= 2.5 * crop.shape[0]
        for change_contrast, center_threshold in ((0, 0), (0, 1), (1, 0), (1, 1)):
            aligned = deskew(crop, change_contrast, center_threshold)
            boxes = self.ocr.predict(aligned, confidence=0.60)
            characters = [[*box, self.ocr.names[box[5]]] for box in boxes]
            if not 7 <= len(characters) <= 10:
                continue

            edge_margin = max(2, round(aligned.shape[0] * 0.05))
            if long_plate and any(box[0] < edge_margin or box[2] > aligned.shape[1] - edge_margin
                                  for box in characters):
                continue

            corrected = correct_hm_characters(aligned, characters)
            plate = normalize_ocr_plate(read_plate(characters, adaptive_tolerance=long_plate))
            score = sum(box[4] for box in characters) / len(characters)
            if not PLATE_FORMAT.fullmatch(plate):
                if preview[1] is None or score > preview[1]:
                    preview = plate, score
                continue
            strong_read = not long_plate or min(box[4] for box in characters) >= 0.75
            if not candidates and strong_read and not corrected and "H" not in plate and "M" not in plate:
                return plate, score

            votes = candidates.setdefault(plate, [])
            votes.append((score, corrected))
            if len(votes) >= 3:
                return plate, sum(value for value, _ in votes) / len(votes)

        if not candidates:
            plate, score = preview
            return (plate, min(score, REVIEW_SCORE)) if plate else (None, None)
        plate, votes = max(candidates.items(), key=lambda item: (len(item[1]), max(item[1])))
        score = sum(value for value, _ in votes) / len(votes)
        tied = any(other != plate and len(other_votes) == len(votes)
                   for other, other_votes in candidates.items())
        if tied or (len(votes) == 1 and votes[0][1]):
            score = min(score, REVIEW_SCORE)
        return plate, score
