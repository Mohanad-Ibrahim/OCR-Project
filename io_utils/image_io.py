from pathlib import Path

import cv2
import numpy as np


def read_image(path: str):
    image_bytes = np.fromfile(path, dtype=np.uint8)
    image = cv2.imdecode(image_bytes, cv2.IMREAD_COLOR)

    if image is None:
        raise FileNotFoundError(f"Cannot read image: {path}")

    return image


def save_image(path: Path, image):
    path.parent.mkdir(parents=True, exist_ok=True)

    ext = path.suffix.lower()
    if ext not in [".png", ".jpg", ".jpeg"]:
        path = path.with_suffix(".png")
        ext = ".png"

    ok, encoded = cv2.imencode(ext, image)
    if not ok:
        raise RuntimeError(f"Cannot save image: {path}")

    encoded.tofile(str(path))
