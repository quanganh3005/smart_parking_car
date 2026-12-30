"""Run the exported YOLO detection heads with ONNX Runtime on CPU."""

from ast import literal_eval

import cv2
import numpy as np
import onnxruntime


class PlateOnnx:
    def __init__(self, path):
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = 4
        self.session = onnxruntime.InferenceSession(
            str(path), sess_options=options, providers=["CPUExecutionProvider"]
        )
        self.input_name = self.session.get_inputs()[0].name
        metadata = self.session.get_modelmeta().custom_metadata_map
        self.names = literal_eval(metadata["names"])
        self.stride = int(metadata["stride"])
        self.input_height, self.input_width = literal_eval(metadata["imgsz"])

    def predict(self, frame, confidence):
        height, width = frame.shape[:2]
        gain = min(self.input_width / width, self.input_height / height)
        resized_width, resized_height = round(width * gain), round(height * gain)
        pad_x = (self.input_width - resized_width) % self.stride
        pad_y = (self.input_height - resized_height) % self.stride
        left, top = pad_x // 2, pad_y // 2
        image = cv2.resize(frame, (resized_width, resized_height))
        image = cv2.copyMakeBorder(image, top, pad_y - top, left, pad_x - left,
                                   cv2.BORDER_CONSTANT, value=(114, 114, 114))
        tensor = np.ascontiguousarray(image[:, :, ::-1].transpose(2, 0, 1)[None], dtype=np.float32)
        tensor /= 255
        prediction = self.session.run(None, {self.input_name: tensor})[0][0].T

        class_ids = prediction[:, 4:].argmax(axis=1)
        scores = prediction[np.arange(len(prediction)), class_ids + 4]
        selected = scores > confidence
        if not selected.any():
            return []

        scores = scores[selected]
        class_ids = class_ids[selected]
        boxes = prediction[selected, :4]
        boxes[:, :2] -= boxes[:, 2:] / 2
        keep = cv2.dnn.NMSBoxesBatched(
            boxes.tolist(), scores.tolist(), class_ids.tolist(), confidence, 0.45
        )
        results = []
        for index in keep[:300]:
            x, y, w, h = boxes[index]
            x1 = float(np.clip((x - left) / gain, 0, width))
            y1 = float(np.clip((y - top) / gain, 0, height))
            x2 = float(np.clip((x + w - left) / gain, 0, width))
            y2 = float(np.clip((y + h - top) / gain, 0, height))
            results.append([x1, y1, x2, y2, float(scores[index]), int(class_ids[index])])
        return results
