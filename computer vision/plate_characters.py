"""Sửa ký tự dễ nhầm theo vị trí và kiểm tra riêng nét chữ M/H."""

import re

import cv2
import numpy as np


# Các cặp có nét gần nhau từ util.py và utilne.py của COMPUTERVISION.
DIGIT_FROM_LETTER = str.maketrans({"O": "0", "D": "0", "Q": "0", "I": "1", "L": "1", "Z": "2", "J": "3",
                                  "A": "4", "S": "5", "G": "6", "B": "8"})
LETTER_FROM_DIGIT = str.maketrans({"0": "O", "1": "I", "2": "Z", "3": "J",
                                  "4": "A", "5": "S", "6": "G", "8": "B"})


def normalize_ocr_plate(text):
    """Chỉ đổi ký tự khi cấu trúc biển số xác định được vị trí chữ hoặc số."""
    rows = [re.sub(r"[^A-Z0-9]", "", row) for row in text.upper().split("-")]
    plate = "".join(rows)
    if len(plate) < 7:
        return plate

    number_length = len(rows[1]) if len(rows) == 2 and len(rows[1]) in (4, 5) else 4
    prefix = plate[:2].translate(DIGIT_FROM_LETTER)
    first_series_letter = plate[2:3].translate(LETTER_FROM_DIGIT)
    series = plate[3:-number_length]
    number = plate[-number_length:].translate(DIGIT_FROM_LETTER)
    return prefix + first_series_letter + series + number


def distinguish_hm(image):
    """Nhận dấu hiệu rõ của thanh ngang H hoặc hai nét chéo đi xuống của M."""
    if min(image.shape[:2]) < 7:
        return None
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    _, mask = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    if np.count_nonzero(mask) > mask.size * 0.60:
        mask = cv2.bitwise_not(mask)

    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    if count < 2:
        return None
    component = 1 + int(stats[1:, cv2.CC_STAT_AREA].argmax())
    x, y, width, height, _ = stats[component]
    if width < 7 or height < 7:
        return None
    glyph = labels[y:y + height, x:x + width] == component

    column_heights = []
    for start, end in ((0.24, 0.36), (0.43, 0.57), (0.64, 0.76)):
        ink_rows, _ = np.nonzero(glyph[:, int(width * start):max(int(width * start) + 1, int(width * end))])
        if not ink_rows.size:
            return None
        column_heights.append(float(np.median(ink_rows)) / height)
    left, center, right = column_heights

    interior = glyph[int(height * 0.30):int(height * 0.75), width // 5:width - width // 5]
    bar = float(interior.mean(axis=1).max())
    spread = max(column_heights) - min(column_heights)
    if bar >= 0.85 and spread <= 0.14:
        return "H"
    if bar <= 0.80 and center - max(left, right) >= 0.14 and abs(left - right) <= 0.12:
        return "M"
    return None


def correct_hm_characters(image, characters):
    """Kiểm tra lại đúng vùng YOLO nhận là H hoặc M. Trả về việc có đổi chữ hay không."""
    changed = False
    for box in characters:
        if box[-1] not in ("H", "M"):
            continue
        x1, y1, x2, y2 = map(int, box[:4])
        glyph = image[max(0, y1):max(0, y2), max(0, x1):max(0, x2)]
        letter = distinguish_hm(glyph)
        if letter and letter != box[-1]:
            box[-1] = letter
            changed = True
    return changed
