"""Convert the two bundled YOLOv5 checkpoints for Ultralytics ONNX inference."""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import onnx
import torch


VISION_DIR = Path(__file__).resolve().parent
MODEL_DIR = VISION_DIR / "models"
MODEL_NAMES = ("LP_detector_nano_61", "LP_ocr_nano_62")


class UltralyticsOutput(torch.nn.Module):
    def __init__(self, model):
        super().__init__()
        self.model = model

    def forward(self, images):
        predictions = self.model(images)[0]
        boxes = predictions[..., :4]
        class_scores = predictions[..., 4:5] * predictions[..., 5:]
        return torch.cat((boxes, class_scores), dim=-1).transpose(1, 2).contiguous()


def export_model(name, load_model):
    checkpoint = MODEL_DIR / f"{name}.pt"
    if not checkpoint.is_file():
        raise FileNotFoundError(checkpoint)
    model = load_model(str(checkpoint), map_location=torch.device("cpu"), inplace=False)
    model.model[-1].onnx_dynamic = True
    model.model[-1].export = True
    wrapper = UltralyticsOutput(model).eval()

    with TemporaryDirectory(prefix="parking-onnx-", dir=MODEL_DIR) as temp_dir:
        output = Path(temp_dir) / f"{name}.onnx"
        with torch.no_grad():
            torch.onnx.export(
                wrapper,
                (torch.zeros(1, 3, 640, 640),),
                str(output),
                input_names=["images"],
                output_names=["output0"],
                dynamic_axes={
                    "images": {0: "batch", 2: "height", 3: "width"},
                    "output0": {0: "batch", 2: "anchors"},
                },
                opset_version=17,
                dynamo=False,
                external_data=False,
            )
        graph = onnx.load(output)
        onnx.helper.set_model_props(graph, {
            "description": "Smart Parking reference YOLOv5 checkpoint with Ultralytics detection output",
            "task": "detect",
            "stride": str(int(model.stride.max())),
            "batch": "1",
            "imgsz": "[640, 640]",
            "names": repr(model.names),
            "args": repr({"batch": 1, "dynamic": True, "nms": False}),
        })
        onnx.checker.check_model(graph)
        onnx.save(graph, output)
        destination = output.replace(MODEL_DIR / output.name)
    print(f"Exported {destination.name}")


if __name__ == "__main__":
    sys.path.insert(0, str(VISION_DIR / "yolov5_reference"))
    from models.experimental import attempt_load

    torch.set_num_threads(min(4, torch.get_num_threads()))
    for model_name in MODEL_NAMES:
        export_model(model_name, attempt_load)
