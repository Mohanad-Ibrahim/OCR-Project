from core.models import OCRToken


def box_center(box: list[int]) -> tuple[float, float]:
    x1, y1, x2, y2 = box
    return (x1 + x2) / 2, (y1 + y2) / 2


def merge_boxes(boxes: list[list[int]]) -> list[int]:
    return [
        min(box[0] for box in boxes),
        min(box[1] for box in boxes),
        max(box[2] for box in boxes),
        max(box[3] for box in boxes),
    ]


def avg_confidence(tokens: list[OCRToken]) -> float | None:
    vals = [t.confidence for t in tokens if t.confidence is not None]
    if not vals:
        return None
    return sum(vals) / len(vals)
