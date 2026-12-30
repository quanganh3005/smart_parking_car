import sys
from functools import lru_cache
from pathlib import Path
import easyocr
import re
import cv2
import numpy as np

@lru_cache(maxsize=1)
def _get_reader():
    ocr_directory = Path(sys.prefix) / 'easyocr'
    return easyocr.Reader(
        ['en', 'vi'],
        gpu=False,
        model_storage_directory=str(ocr_directory / 'model'),
        user_network_directory=str(ocr_directory / 'user_network'),
    )

# Extended mapping dictionaries for character conversion
dict_char_to_int = {
    'O': '0', 'I': '1', 'J': '3', 'A': '4', 'G': '6', 'S': '5',
    'Z': '2', 'B': '8', 'D': '0', 'Q': '0', 'R': '8', 'T': '7',
    'L': '1', 'F': '8', 'H': '8', 'U': '0', 'V': '0', 'W': '0',
    'X': '0', 'Y': '0', 'C': '0', 'E': '8', 'K': '0', 'M': '0',
    'N': '0', 'P': '0', 'À': 'A', 'Á': 'A', 'Ả': 'A', 'Ã': 'A',
    'Ạ': 'A', 'È': 'E', 'É': 'E', 'Ẻ': 'E', 'Ẽ': 'E', 'Ẹ': 'E',
    'Ì': 'I', 'Í': 'I', 'Ỉ': 'I', 'Ĩ': 'I', 'Ị': 'I', 'Ò': 'O',
    'Ó': 'O', 'Ỏ': 'O', 'Õ': 'O', 'Ọ': 'O', 'Ù': 'U', 'Ú': 'U',
    'Ủ': 'U', 'Ũ': 'U', 'Ụ': 'U', 'Ỳ': 'Y', 'Ý': 'Y', 'Ỷ': 'Y',
    'Ỹ': 'Y', 'Ỵ': 'Y', 'Đ': 'D'
}

dict_int_to_char = {
    '0': 'O', '1': 'I', '3': 'J', '4': 'A', '6': 'G', '5': 'S',
    '2': 'Z', '8': 'B', '7': 'T'
}

def draw_border(img, top_left, bottom_right, color=(0, 255, 0), thickness=10, line_length_x=200, line_length_y=200):
    x1, y1 = top_left
    x2, y2 = bottom_right
    cv2.line(img, (x1, y1), (x1, y1 + line_length_y), color, thickness)  # -- top-left
    cv2.line(img, (x1, y1), (x1 + line_length_x, y1), color, thickness)
    cv2.line(img, (x1, y2), (x1, y2 - line_length_y), color, thickness)  # -- bottom-left
    cv2.line(img, (x1, y2), (x1 + line_length_x, y2), color, thickness)
    cv2.line(img, (x2, y1), (x2 - line_length_x, y1), color, thickness)  # -- top-right
    cv2.line(img, (x2, y1), (x2, y1 + line_length_y), color, thickness)
    cv2.line(img, (x2, y2), (x2, y2 - line_length_y), color, thickness)  # -- bottom-right
    cv2.line(img, (x2, y2), (x2 - line_length_x, y2), color, thickness)
    return img


def write_csv(results, output_path):
    """
    Write the results to a CSV file.
    Args:
        results (dict): Dictionary containing the results.
        output_path (str): Path to the output CSV file.
    """
    with open(output_path, 'w') as f:
        f.write('{},{},{},{},{},{},{}\n'.format('frame_nmr', 'car_id', 'car_bbox',
                                                'license_plate_bbox', 'license_plate_bbox_score', 'license_number',
                                                'license_number_score'))
        for frame_nmr in results.keys():
            for car_id in results[frame_nmr].keys():
                if 'car' in results[frame_nmr][car_id].keys() and \
                        'license_plate' in results[frame_nmr][car_id].keys() and \
                        'text' in results[frame_nmr][car_id]['license_plate'].keys():
                    f.write('{},{},{},{},{},{},{}\n'.format(frame_nmr,
                                                            car_id,
                                                            '[{} {} {} {}]'.format(
                                                                results[frame_nmr][car_id]['car']['bbox'][0],
                                                                results[frame_nmr][car_id]['car']['bbox'][1],
                                                                results[frame_nmr][car_id]['car']['bbox'][2],
                                                                results[frame_nmr][car_id]['car']['bbox'][3]),
                                                            '[{} {} {} {}]'.format(
                                                                results[frame_nmr][car_id]['license_plate']['bbox'][0],
                                                                results[frame_nmr][car_id]['license_plate']['bbox'][1],
                                                                results[frame_nmr][car_id]['license_plate']['bbox'][2],
                                                                results[frame_nmr][car_id]['license_plate']['bbox'][3]),
                                                            results[frame_nmr][car_id]['license_plate']['bbox_score'],
                                                            results[frame_nmr][car_id]['license_plate']['text'],
                                                            results[frame_nmr][car_id]['license_plate']['text_score'])
                            )
        f.close()


def license_complies_format(text):
    """
    Kiểm tra định dạng biển số Việt Nam (ô tô & xe máy).
    Biển số hợp lệ từ 5 đến 10 ký tự chữ và số.
    """
    cleaned = re.sub(r'[^A-Z0-9]', '', text.upper())
    if len(cleaned) < 5 or len(cleaned) > 10:
        return False
    return True


def is_vietnamese_char(char):
    """
    Xử lý ký tự tiếng Việt đặc biệt
    Check if character is a Vietnamese letter"""
    vietnamese_chars = "ÀÁẢÃẠÈÉẺẼẸÌÍỈĨỊÒÓỎÕỌÙÚỦŨỤỲÝỶỸỴÂĂÊÔƠƯĐ"
    return char in vietnamese_chars


def format_license(text):
    """
    Định dạng biển số Việt Nam chuẩn (vd: 29A-123.45 hoặc 29A-12345).
    """
    cleaned = re.sub(r'[^A-Z0-9]', '', text.upper())
    res = list(cleaned)
    for i in range(min(2, len(res))):
        if res[i] in dict_char_to_int:
            res[i] = dict_char_to_int[res[i]]
            
    s = "".join(res)
    match = re.match(r'^([0-9]{2})([A-Z0-9]{1,2})([0-9]{4,5})$', s)
    if match:
        prov, series, num = match.groups()
        if len(num) == 5:
            return f"{prov}{series}-{num[:3]}.{num[3:]}"
        else:
            return f"{prov}{series}-{num}"
            
    if len(s) >= 7:
        return s[:3] + '-' + s[3:]
    return s


def normalize_vietnamese_char(char):
    """Normalize Vietnamese characters to non-accented form"""
    vietnamese_map = {
        'À': 'A', 'Á': 'A', 'Ả': 'A', 'Ã': 'A', 'Ạ': 'A',
        'È': 'E', 'É': 'E', 'Ẻ': 'E', 'Ẽ': 'E', 'Ẹ': 'E',
        'Ì': 'I', 'Í': 'I', 'Ỉ': 'I', 'Ĩ': 'I', 'Ị': 'I',
        'Ò': 'O', 'Ó': 'O', 'Ỏ': 'O', 'Õ': 'O', 'Ọ': 'O',
        'Ù': 'U', 'Ú': 'U', 'Ủ': 'U', 'Ũ': 'U', 'Ụ': 'U',
        'Ỳ': 'Y', 'Ý': 'Y', 'Ỷ': 'Y', 'Ỹ': 'Y', 'Ỵ': 'Y',
        'Â': 'A', 'Ă': 'A', 'Ê': 'E', 'Ô': 'O', 'Ơ': 'O',
        'Ư': 'U', 'Đ': 'D'
    }
    return vietnamese_map.get(char, char)


def preprocess_image(image):
    """
    Preprocess the license plate image for better OCR results.
    """
    if len(image.shape) == 3:
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    else:
        gray = image

    gray = cv2.bilateralFilter(gray, 11, 17, 17)
    thresh = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                   cv2.THRESH_BINARY, 11, 2)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
    thresh = cv2.morphologyEx(thresh, cv2.MORPH_CLOSE, kernel)
    return thresh


def read_license_plate(license_plate_crop):
    """
    Đọc chữ biển số từ cropped image bằng EasyOCR.
    Tự động phóng to (upscale) và thử nhiều phương pháp xử lý ảnh để đạt tỉ lệ nhận diện cao nhất.
    """
    if license_plate_crop is None or license_plate_crop.size == 0:
        return None, None

    h, w = license_plate_crop.shape[:2]
    # Phóng to ảnh 3x bằng BICUBIC để chữ rõ nét
    scaled = cv2.resize(license_plate_crop, (max(w * 3, 150), max(h * 3, 50)), interpolation=cv2.INTER_CUBIC)
    gray = cv2.cvtColor(scaled, cv2.COLOR_BGR2GRAY)

    # Ảnh tăng tương phản CLAHE
    clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))
    enhanced = clahe.apply(gray)
    _, thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

    reader = _get_reader()
    all_results = []

    for img_variant in [scaled, enhanced, cv2.cvtColor(enhanced, cv2.COLOR_GRAY2BGR), thresh]:
        detections = reader.readtext(img_variant)
        if not detections:
            continue

        # Sắp xếp các box từ trên xuống dưới, từ trái sang phải (xử lý biển 2 dòng)
        detections.sort(key=lambda d: (d[0][0][1], d[0][0][0]))

        combined_text = "".join([d[1] for d in detections])
        avg_score = sum([d[2] for d in detections]) / len(detections)

        if license_complies_format(combined_text):
            fmt_text = format_license(combined_text)
            all_results.append((fmt_text, avg_score))

    if all_results:
        all_results.sort(key=lambda x: x[1], reverse=True)
        return all_results[0]

    return None, None


def get_car(license_plate, vehicle_track_ids):
    """
    Retrieve the vehicle coordinates and ID based on the license plate coordinates.
    Args:
        license_plate (tuple): Tuple containing the coordinates of the license plate (x1, y1, x2, y2, score, class_id).
        vehicle_track_ids (list): List of vehicle track IDs and their corresponding coordinates.
    Returns:
        tuple: Tuple containing the vehicle coordinates (x1, y1, x2, y2) and ID.
    """
    x1, y1, x2, y2, score, class_id = license_plate
    foundIt = False
    for j in range(len(vehicle_track_ids)):
        xcar1, ycar1, xcar2, ycar2, car_id = vehicle_track_ids[j]
        if x1 > xcar1 and y1 > ycar1 and x2 < xcar2 and y2 < ycar2:
            car_indx = j
            foundIt = True
            break
    if foundIt:
        return vehicle_track_ids[car_indx]
    return -1, -1, -1, -1, -1