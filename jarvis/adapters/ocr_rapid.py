"""RapidOCR on CPU, fully local. read(PIL image) -> [(text, (x, y, w, h))]."""
import numpy as np
from rapidocr_onnxruntime import RapidOCR


class OCR:
    def __init__(self, cfg):
        self.engine = RapidOCR()

    def read(self, image):
        scale = min(1.0, 1440 / max(1, image.width))        # half the time on a 1080p screen, text stays readable
        if scale < 1:
            image = image.resize((round(image.width * scale), round(image.height * scale)))
        result, _ = self.engine(np.array(image.convert("RGB"))[:, :, ::-1])
        out = []
        for box, text, score in result or []:
            xs, ys = [p[0] for p in box], [p[1] for p in box]
            if float(score) >= 0.5:
                out.append((text, (int(min(xs) / scale), int(min(ys) / scale), int((max(xs) - min(xs)) / scale), int((max(ys) - min(ys)) / scale))))
        return out


def create(cfg):
    return OCR(cfg)
