from config.settings import AppSettings
from core.models import OCRToken
# from modelscope.preprocessors.ofa.ocr_recognition import ocr_resize
from utils.geometry import box_center


def create_paddle_engine(settings: AppSettings):
    from paddleocr import PaddleOCR

    try:
        return PaddleOCR(
            lang=settings.paddle_lang,
            device=settings.device,
            use_doc_orientation_classify=False,
            use_doc_unwarping=False,
            use_textline_orientation=False,
        )
    except TypeError:
        return PaddleOCR(
            lang=settings.paddle_lang,
            use_angle_cls=False,
            use_gpu=settings.device.lower().startswith("gpu"),
        )


def extract_tokens_from_paddle_predict_output(raw_output) -> list[OCRToken]:
    tokens: list[OCRToken] = []

    for res in raw_output:
        if hasattr(res, "json"):
            data = res.json.get("res", {})
        elif isinstance(res, dict):
            data = res.get("res", res)
        else:
            continue

        ocr_res = data.get("overall_ocr_res", data)
        rec_texts = ocr_res.get("rec_texts", [])
        rec_scores = ocr_res.get("rec_scores", [])
        rec_boxes = ocr_res.get("rec_boxes", [])

        for i, text in enumerate(rec_texts):
            if i >= len(rec_boxes):
                continue

            box = rec_boxes[i]
            if not box or len(box) != 4:
                continue

            score = float(rec_scores[i]) if i < len(rec_scores) and rec_scores[i] is not None else None
            box = [int(v) for v in box]
            cx, cy = box_center(box)

            tokens.append(
                OCRToken(
                    text=str(text).strip(),
                    bbox=box,
                    confidence=score,
                    cx=cx,
                    cy=cy,
                )
            )

    return tokens


def extract_tokens_from_paddle_legacy_output(raw_output) -> list[OCRToken]:
    tokens: list[OCRToken] = []

    if not raw_output:
        return tokens

    if isinstance(raw_output, list) and len(raw_output) > 0 and isinstance(raw_output[0], list):
        page_items = raw_output[0]
    else:
        page_items = raw_output

    for item in page_items:
        if not item or len(item) < 2:
            continue

        poly = item[0]
        rec = item[1]

        if not poly or len(poly) < 4:
            continue

        xs = [p[0] for p in poly]
        ys = [p[1] for p in poly]
        box = [int(min(xs)), int(min(ys)), int(max(xs)), int(max(ys))]

        if isinstance(rec, (list, tuple)) and len(rec) >= 2:
            text = str(rec[0]).strip()
            score = float(rec[1])
        else:
            text = str(rec).strip()
            score = None

        cx, cy = box_center(box)

        tokens.append(
            OCRToken(
                text=text,
                bbox=box,
                confidence=score,
                cx=cx,
                cy=cy,
            )
        )

    return tokens


def run_paddle_ocr(image_path: str, settings: AppSettings ,ocr=None) -> list[OCRToken]:
    ocr1 = ocr

    try:
        raw_output = ocr1.predict(image_path)
        tokens = extract_tokens_from_paddle_predict_output(raw_output)
        for token in tokens:
            print(token)

        if tokens:
            return tokens
    except Exception:
        pass

    try:
        raw_output = ocr1.ocr(image_path, cls=False)
        return extract_tokens_from_paddle_legacy_output(raw_output)
    except Exception as e:
        raise RuntimeError(f"PaddleOCR failed: {e}") from e
