from __future__ import annotations

import argparse
import json
import random
import re
import shutil
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont, features

try:
    from fpdf import FPDF
except ModuleNotFoundError:  # pragma: no cover - depends on local optional package
    FPDF = None

try:
    import arabic_reshaper
    from bidi.algorithm import get_display
except ModuleNotFoundError:  # pragma: no cover - RAQM usually handles Arabic in tests
    arabic_reshaper = None
    get_display = None


GENERATOR_VERSION = "1.0"
DEFAULT_OUTPUT_DIR = "generated_lab_dataset"
DEFAULT_SEED = 2026
REQUIRED_COLUMNS = ["test_name", "result_value", "unit", "reference_range"]

REPORT_TYPES = ["cbc", "diabetes"]
LANGUAGES = ["en", "ar"]
LAYOUTS = ["simple", "bordered", "compact"]
ALL_VARIANTS = [
    "clean",
    "rotation_left_light",
    "rotation_right_light",
    "rotation_left_heavy",
    "rotation_right_heavy",
    "perspective_light",
    "perspective_heavy",
    "shadow_light",
    "shadow_heavy",
    "blur_light",
    "blur_heavy",
    "gaussian_noise_light",
    "gaussian_noise_heavy",
    "low_contrast",
    "high_contrast",
    "underexposed",
    "overexposed",
    "jpeg_compression_light",
    "jpeg_compression_heavy",
    "partial_crop_light",
    "mixed_easy",
    "mixed_medium",
    "mixed_hard",
]

VARIANT_DIFFICULTY = {
    "clean": "clean",
    "rotation_left_light": "easy",
    "rotation_right_light": "easy",
    "rotation_left_heavy": "medium",
    "rotation_right_heavy": "medium",
    "perspective_light": "easy",
    "perspective_heavy": "hard",
    "shadow_light": "easy",
    "shadow_heavy": "medium",
    "blur_light": "easy",
    "blur_heavy": "hard",
    "gaussian_noise_light": "easy",
    "gaussian_noise_heavy": "medium",
    "low_contrast": "medium",
    "high_contrast": "easy",
    "underexposed": "medium",
    "overexposed": "medium",
    "jpeg_compression_light": "easy",
    "jpeg_compression_heavy": "hard",
    "partial_crop_light": "medium",
    "mixed_easy": "easy",
    "mixed_medium": "medium",
    "mixed_hard": "hard",
}

KNOWN_BAD_SOURCE_NAMES = {
    "Hemogin",
    "Red ood Cells",
    "White Blood lls",
    "Platets",
    "Fting Blood Sugar",
    "Sem Ceatinine",
    "Blod Urea Niogen",
}

FONT_CANDIDATES = [
    "fonts/NotoNaskhArabic-Regular.ttf",
    "fonts/Amiri-Regular.ttf",
    "fonts/Cairo-Regular.ttf",
    r"C:\Windows\Fonts\tahoma.ttf",
    r"C:\Windows\Fonts\arial.ttf",
    "arial.ttf",
]
ARABIC_RE = re.compile(r"[\u0600-\u06FF]")
PILLOW_HAS_RAQM = bool(features.check("raqm"))


@dataclass(frozen=True)
class LabRow:
    test_name_en: str
    test_name_ar: str
    canonical_name: str
    test_code: str
    result_value: str
    unit: str
    reference_range: str

    def test_name(self, language: str) -> str:
        return self.test_name_ar if language == "ar" else self.test_name_en


@dataclass(frozen=True)
class Patient:
    name_en: str
    name_ar: str
    date: str

    def name(self, language: str) -> str:
        return self.name_ar if language == "ar" else self.name_en


@dataclass
class GenerationConfig:
    output_dir: Path
    seed: int
    languages: list[str]
    report_types: list[str]
    layouts: list[str]
    variants: list[str]
    reports_per_layout: int
    image_width: int
    image_height: int
    include_pdf: bool
    overwrite: bool


CBC_ROWS = [
    LabRow("Hemoglobin", "الهيموغلوبين (Hb)", "Hemoglobin", "HGB", "13.5", "g/dL", "13.0 - 17.0"),
    LabRow("Red Blood Cell Count", "عدد كريات الدم الحمراء", "Red Blood Cell Count", "RBC", "4.8", "x10^6/uL", "4.5 - 5.5"),
    LabRow("White Blood Cell Count", "عدد كريات الدم البيضاء", "White Blood Cell Count", "WBC", "7.2", "x10^3/uL", "4.0 - 11.0"),
    LabRow("Platelet Count", "عدد الصفائح الدموية", "Platelet Count", "PLT", "210", "x10^3/uL", "150 - 400"),
    LabRow("Hematocrit", "الهيماتوكريت", "Hematocrit", "HCT", "42", "%", "40 - 50"),
    LabRow("Mean Corpuscular Volume", "متوسط حجم الكرية", "Mean Corpuscular Volume", "MCV", "87.5", "fL", "80 - 100"),
    LabRow("Mean Corpuscular Hemoglobin", "متوسط هيموغلوبين الكرية", "Mean Corpuscular Hemoglobin", "MCH", "29.0", "pg", "27 - 33"),
    LabRow("Mean Corpuscular Hemoglobin Concentration", "متوسط تركيز هيموغلوبين الكرية", "Mean Corpuscular Hemoglobin Concentration", "MCHC", "33.2", "g/dL", "32 - 36"),
    LabRow("Red Cell Distribution Width", "عرض توزيع كريات الدم الحمراء", "Red Cell Distribution Width", "RDW", "13.1", "%", "11.5 - 14.5"),
    LabRow("Neutrophils", "العدلات", "Neutrophils", "NEUT", "61", "%", "40 - 75"),
    LabRow("Lymphocytes", "الخلايا اللمفاوية", "Lymphocytes", "LYMPH", "30", "%", "20 - 45"),
    LabRow("Monocytes", "الوحيدات", "Monocytes", "MONO", "5", "%", "2 - 10"),
    LabRow("Eosinophils", "الحمضات", "Eosinophils", "EOS", "3", "%", "1 - 6"),
    LabRow("Basophils", "القعدات", "Basophils", "BASO", "1", "%", "0 - 2"),
]

DIABETES_ROWS = [
    LabRow("Fasting Blood Glucose", "سكر الدم الصائم", "Fasting Blood Glucose", "FBG", "105", "mg/dL", "70 - 100"),
    LabRow("Random Blood Glucose", "سكر الدم العشوائي", "Random Blood Glucose", "RBG", "148", "mg/dL", "70 - 140"),
    LabRow("Postprandial Blood Glucose", "سكر الدم بعد الطعام", "Postprandial Blood Glucose", "PPBG", "156", "mg/dL", "< 140"),
    LabRow("HbA1c", "السكر التراكمي (HbA1c)", "HbA1c", "HBA1C", "5.8", "%", "< 5.7"),
    LabRow("Estimated Average Glucose", "متوسط السكر التقديري", "Estimated Average Glucose", "EAG", "120", "mg/dL", "70 - 126"),
    LabRow("Fasting Insulin", "الإنسولين الصائم", "Fasting Insulin", "INS", "8.5", "uIU/mL", "2.6 - 24.9"),
    LabRow("C-Peptide", "الببتيد سي", "C-Peptide", "CPEP", "2.1", "ng/mL", "0.8 - 3.8"),
]

REPORT_ROWS = {
    "cbc": CBC_ROWS,
    "diabetes": DIABETES_ROWS,
}

REPORT_TITLES = {
    ("cbc", "en"): "COMPLETE BLOOD COUNT",
    ("cbc", "ar"): "تقرير تعداد الدم الكامل",
    ("diabetes", "en"): "BLOOD SUGAR PANEL",
    ("diabetes", "ar"): "تقرير فحوصات سكر الدم",
}

COLUMN_LABELS = {
    "en": ["Test Name", "Result", "Unit", "Reference Range"],
    "ar": ["اسم التحليل", "النتيجة", "الوحدة", "المعدل الطبيعي"],
}


def contains_arabic(text: str) -> bool:
    return bool(ARABIC_RE.search(str(text)))


def find_font_path() -> str | None:
    for path in FONT_CANDIDATES:
        if Path(path).exists():
            return path
    return None


FONT_PATH = find_font_path()


def shape_arabic_for_legacy_engines(text: str) -> str:
    if not contains_arabic(text):
        return str(text)
    if arabic_reshaper is None or get_display is None:
        return str(text)
    return get_display(arabic_reshaper.reshape(str(text)))


def prepare_text_for_image(text: str) -> str:
    text = str(text)
    if contains_arabic(text) and not PILLOW_HAS_RAQM:
        return shape_arabic_for_legacy_engines(text)
    return text


def get_text_direction(text: str) -> str | None:
    if PILLOW_HAS_RAQM and contains_arabic(text):
        return "rtl"
    return None


def prepare_text_for_pdf(text: str) -> str:
    return shape_arabic_for_legacy_engines(text) if contains_arabic(text) else str(text)


def load_fonts(width: int) -> tuple[ImageFont.ImageFont, ImageFont.ImageFont, ImageFont.ImageFont, ImageFont.ImageFont]:
    scale = max(0.8, width / 1000)
    sizes = [int(34 * scale), int(24 * scale), int(19 * scale), int(16 * scale)]
    if FONT_PATH:
        try:
            return tuple(ImageFont.truetype(FONT_PATH, size) for size in sizes)  # type: ignore[return-value]
        except OSError:
            pass
    default = ImageFont.load_default()
    return default, default, default, default


def draw_text(draw: ImageDraw.ImageDraw, xy: tuple[float, float], text: str, font: ImageFont.ImageFont, *, fill=(20, 24, 28), anchor: str | None = None) -> None:
    prepared = prepare_text_for_image(text)
    direction = get_text_direction(text)
    try:
        draw.text(xy, prepared, font=font, fill=fill, direction=direction, anchor=anchor)
    except TypeError:
        draw.text(xy, prepared, font=font, fill=fill, anchor=anchor)
    except Exception:
        draw.text(xy, prepared, font=font, fill=fill)


def render_report_image(
    *,
    report_type: str,
    language: str,
    layout: str,
    patient: Patient,
    width: int,
    height: int,
) -> np.ndarray:
    is_ar = language == "ar"
    title_font, header_font, text_font, small_font = load_fonts(width)
    image = Image.new("RGB", (width, height), (248, 250, 249))
    draw = ImageDraw.Draw(image)
    margin_x = int(width * 0.07)
    page_right = width - margin_x
    top = int(height * 0.045)

    title = REPORT_TITLES[(report_type, language)]
    draw_text(draw, (width / 2, top), title, title_font, anchor="ma", fill=(16, 42, 67))
    draw.line((margin_x, top + 45, page_right, top + 45), fill=(35, 79, 114), width=3)

    if is_ar:
        draw_text(draw, (page_right, top + 66), f"اسم المريض: {patient.name(language)}", small_font, anchor="ra")
        draw_text(draw, (page_right, top + 92), f"التاريخ: {patient.date}", small_font, anchor="ra")
    else:
        draw_text(draw, (margin_x, top + 66), f"Patient Name: {patient.name(language)}", small_font)
        draw_text(draw, (margin_x, top + 92), f"Date: {patient.date}", small_font)

    if layout == "compact":
        section_y = top + 130
        fill = (228, 238, 232)
        draw.rounded_rectangle((margin_x, section_y - 10, page_right, section_y + 30), radius=8, fill=fill)
        section = "نتائج الفحوصات" if is_ar else "Laboratory Results"
        draw_text(draw, (page_right - 12 if is_ar else margin_x + 12, section_y), section, header_font, anchor="ra" if is_ar else None)
        table_top = section_y + 55
        row_gap = max(33, int((height - table_top - 70) / max(1, len(REPORT_ROWS[report_type]) + 1)))
    else:
        table_top = top + 145
        row_gap = max(39, int((height - table_top - 70) / max(1, len(REPORT_ROWS[report_type]) + 1)))

    if is_ar:
        cols = {
            "test_name": page_right,
            "result_value": int(width * 0.58),
            "unit": int(width * 0.43),
            "reference_range": int(width * 0.25),
        }
        anchors = {key: "ra" for key in cols}
    else:
        cols = {
            "test_name": margin_x,
            "result_value": int(width * 0.48),
            "unit": int(width * 0.62),
            "reference_range": int(width * 0.75),
        }
        anchors = {key: None for key in cols}

    if layout == "bordered":
        table_bottom = table_top + row_gap * (len(REPORT_ROWS[report_type]) + 1)
        draw.rectangle((margin_x - 10, table_top - 12, page_right + 10, table_bottom), outline=(87, 105, 117), width=2)
        for idx in range(len(REPORT_ROWS[report_type]) + 2):
            y = table_top - 12 + idx * row_gap
            draw.line((margin_x - 10, y, page_right + 10, y), fill=(199, 207, 211), width=1)
        separators = [int(width * value) for value in ([0.43, 0.58, 0.70] if not is_ar else [0.20, 0.38, 0.53])]
        for x in separators:
            draw.line((x, table_top - 12, x, table_bottom), fill=(199, 207, 211), width=1)

    headers = COLUMN_LABELS[language]
    ordered_keys = ["test_name", "result_value", "unit", "reference_range"]
    if is_ar:
        headers = [headers[0], headers[1], headers[2], headers[3]]
    for key, label in zip(ordered_keys, headers):
        draw_text(draw, (cols[key], table_top), label, header_font, anchor=anchors[key], fill=(25, 61, 85))

    draw.line((margin_x, table_top + 28, page_right, table_top + 28), fill=(62, 92, 111), width=2)
    y = table_top + row_gap
    for row_index, row in enumerate(REPORT_ROWS[report_type]):
        fill = (250, 252, 251) if row_index % 2 == 0 else (240, 245, 242)
        if layout in {"bordered", "compact"}:
            draw.rectangle((margin_x - 4, y - 7, page_right + 4, y + row_gap - 8), fill=fill)
        values = {
            "test_name": row.test_name(language),
            "result_value": row.result_value,
            "unit": row.unit,
            "reference_range": row.reference_range,
        }
        for key in ordered_keys:
            draw_text(draw, (cols[key], y), values[key], text_font, anchor=anchors[key])
        y += row_gap

    footer = "Synthetic data only - not a real patient report"
    footer_text = "بيانات تركيبية فقط - ليست تقرير مريض حقيقي" if is_ar else footer
    draw_text(draw, (width / 2, height - 38), footer_text, small_font, anchor="ma", fill=(99, 110, 118))
    return cv2.cvtColor(np.array(image), cv2.COLOR_RGB2BGR)


def add_document_canvas(image: np.ndarray, rng: random.Random, *, scale: float = 0.91) -> np.ndarray:
    h, w = image.shape[:2]
    canvas = np.full((h, w, 3), rng.choice([(214, 207, 194), (207, 215, 209), (222, 216, 203)]), dtype=np.uint8)
    doc_w = int(w * scale)
    doc_h = int(h * scale)
    resized = cv2.resize(image, (doc_w, doc_h), interpolation=cv2.INTER_AREA)
    max_x = max(1, w - doc_w - 8)
    max_y = max(1, h - doc_h - 8)
    x = rng.randint(4, max_x)
    y = rng.randint(4, max_y)
    canvas[y:y + doc_h, x:x + doc_w] = resized
    return canvas


def apply_rotation(image: np.ndarray, rng: random.Random, *, direction: str, strength: str) -> tuple[np.ndarray, dict[str, Any]]:
    angle_base = rng.uniform(1.5, 3.0) if strength == "light" else rng.uniform(6.0, 9.0)
    angle = -angle_base if direction == "left" else angle_base
    h, w = image.shape[:2]
    matrix = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    rotated = cv2.warpAffine(image, matrix, (w, h), flags=cv2.INTER_LINEAR, borderValue=(222, 222, 218))
    return add_document_canvas(rotated, rng, scale=0.94), {"angle_degrees": round(angle, 3)}


def apply_perspective(image: np.ndarray, rng: random.Random, *, strength: str) -> tuple[np.ndarray, dict[str, Any]]:
    h, w = image.shape[:2]
    max_shift = int(min(w, h) * (0.035 if strength == "light" else 0.085))
    src = np.float32([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]])
    dst = np.float32([
        [rng.randint(0, max_shift), rng.randint(0, max_shift)],
        [w - 1 - rng.randint(0, max_shift), rng.randint(0, max_shift)],
        [w - 1 - rng.randint(0, max_shift), h - 1 - rng.randint(0, max_shift)],
        [rng.randint(0, max_shift), h - 1 - rng.randint(0, max_shift)],
    ])
    matrix = cv2.getPerspectiveTransform(src, dst)
    warped = cv2.warpPerspective(image, matrix, (w, h), borderValue=(218, 218, 214))
    return add_document_canvas(warped, rng, scale=0.93), {"max_corner_shift_px": max_shift}


def apply_shadow(image: np.ndarray, rng: random.Random, *, strength: str) -> tuple[np.ndarray, dict[str, Any]]:
    h, w = image.shape[:2]
    yy, xx = np.indices((h, w))
    center_x = rng.randint(int(w * 0.25), int(w * 0.75))
    center_y = rng.randint(int(h * 0.2), int(h * 0.8))
    radius = max(w, h) * (0.9 if strength == "light" else 0.65)
    floor = 0.82 if strength == "light" else 0.58
    distance = np.sqrt((xx - center_x) ** 2 + (yy - center_y) ** 2)
    mask = np.maximum(floor, 1.0 - distance / radius).astype(np.float32)
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV).astype(np.float32)
    hsv[:, :, 2] *= mask
    return np.clip(cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR), 0, 255), {
        "floor": floor,
        "center": [center_x, center_y],
    }


def apply_blur(image: np.ndarray, rng: random.Random, *, strength: str) -> tuple[np.ndarray, dict[str, Any]]:
    kernel = 3 if strength == "light" else 7
    sigma = 0.5 if strength == "light" else 1.6
    return cv2.GaussianBlur(image, (kernel, kernel), sigma), {"kernel": kernel, "sigma": sigma}


def apply_gaussian_noise(image: np.ndarray, rng: random.Random, *, strength: str) -> tuple[np.ndarray, dict[str, Any]]:
    sigma = 4.0 if strength == "light" else 13.0
    np_rng = np.random.default_rng(rng.randint(0, 2**32 - 1))
    noise = np_rng.normal(0, sigma, image.shape)
    noisy = np.clip(image.astype(np.float32) + noise, 0, 255).astype(np.uint8)
    return noisy, {"sigma": sigma}


def apply_contrast(image: np.ndarray, rng: random.Random, *, mode: str) -> tuple[np.ndarray, dict[str, Any]]:
    alpha = 0.68 if mode == "low" else 1.28
    beta = 26 if mode == "low" else -18
    return cv2.convertScaleAbs(image, alpha=alpha, beta=beta), {"alpha": alpha, "beta": beta}


def apply_exposure(image: np.ndarray, rng: random.Random, *, mode: str) -> tuple[np.ndarray, dict[str, Any]]:
    factor = 0.72 if mode == "under" else 1.22
    beta = -16 if mode == "under" else 18
    return cv2.convertScaleAbs(image, alpha=factor, beta=beta), {"alpha": factor, "beta": beta}


def apply_jpeg_compression(image: np.ndarray, rng: random.Random, *, strength: str) -> tuple[np.ndarray, dict[str, Any]]:
    quality = 72 if strength == "light" else 34
    ok, encoded = cv2.imencode(".jpg", image, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if not ok:
        raise RuntimeError("JPEG compression failed.")
    decoded = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
    return decoded, {"quality": quality}


def apply_partial_crop(image: np.ndarray, rng: random.Random, *, strength: str = "light") -> tuple[np.ndarray, dict[str, Any]]:
    h, w = image.shape[:2]
    crop_px = int(min(w, h) * (0.025 if strength == "light" else 0.06))
    left = rng.randint(0, crop_px)
    top = rng.randint(0, crop_px)
    right = rng.randint(0, crop_px)
    bottom = rng.randint(0, crop_px)
    cropped = image[top:h - bottom if bottom else h, left:w - right if right else w]
    resized = cv2.resize(cropped, (w, h), interpolation=cv2.INTER_LINEAR)
    return resized, {"left": left, "top": top, "right": right, "bottom": bottom}


def apply_mixed_distortion(image: np.ndarray, rng: random.Random, *, difficulty: str) -> tuple[np.ndarray, dict[str, Any]]:
    steps: list[dict[str, Any]] = []
    result = image.copy()
    if difficulty == "easy":
        result, params = apply_rotation(result, rng, direction=rng.choice(["left", "right"]), strength="light")
        steps.append({"type": "rotation", "parameters": params})
        result, params = apply_shadow(result, rng, strength="light")
        steps.append({"type": "shadow", "parameters": params})
    elif difficulty == "medium":
        result, params = apply_perspective(result, rng, strength="light")
        steps.append({"type": "perspective", "parameters": params})
        result, params = apply_shadow(result, rng, strength="heavy")
        steps.append({"type": "shadow", "parameters": params})
        result, params = apply_jpeg_compression(result, rng, strength="light")
        steps.append({"type": "jpeg_compression", "parameters": params})
    else:
        result, params = apply_perspective(result, rng, strength="heavy")
        steps.append({"type": "perspective", "parameters": params})
        result, params = apply_shadow(result, rng, strength="heavy")
        steps.append({"type": "shadow", "parameters": params})
        result, params = apply_blur(result, rng, strength="light")
        steps.append({"type": "blur", "parameters": params})
        result, params = apply_jpeg_compression(result, rng, strength="heavy")
        steps.append({"type": "jpeg_compression", "parameters": params})
        result, params = apply_partial_crop(result, rng, strength="light")
        steps.append({"type": "partial_crop", "parameters": params})
    return result, {"steps": steps}


def apply_variant(image: np.ndarray, variant: str, rng: random.Random) -> tuple[np.ndarray, dict[str, Any]]:
    if variant == "clean":
        return image.copy(), {"type": "clean", "parameters": {}}
    if variant.startswith("rotation_left"):
        strength = "heavy" if variant.endswith("heavy") else "light"
        distorted, params = apply_rotation(image, rng, direction="left", strength=strength)
        return distorted, {"type": variant, "parameters": params}
    if variant.startswith("rotation_right"):
        strength = "heavy" if variant.endswith("heavy") else "light"
        distorted, params = apply_rotation(image, rng, direction="right", strength=strength)
        return distorted, {"type": variant, "parameters": params}
    if variant.startswith("perspective"):
        strength = "heavy" if variant.endswith("heavy") else "light"
        distorted, params = apply_perspective(image, rng, strength=strength)
        return distorted, {"type": variant, "parameters": params}
    if variant.startswith("shadow"):
        strength = "heavy" if variant.endswith("heavy") else "light"
        distorted, params = apply_shadow(image, rng, strength=strength)
        return distorted, {"type": variant, "parameters": params}
    if variant.startswith("blur"):
        strength = "heavy" if variant.endswith("heavy") else "light"
        distorted, params = apply_blur(image, rng, strength=strength)
        return distorted, {"type": variant, "parameters": params}
    if variant.startswith("gaussian_noise"):
        strength = "heavy" if variant.endswith("heavy") else "light"
        distorted, params = apply_gaussian_noise(image, rng, strength=strength)
        return distorted, {"type": variant, "parameters": params}
    if variant == "low_contrast":
        distorted, params = apply_contrast(image, rng, mode="low")
        return distorted, {"type": variant, "parameters": params}
    if variant == "high_contrast":
        distorted, params = apply_contrast(image, rng, mode="high")
        return distorted, {"type": variant, "parameters": params}
    if variant == "underexposed":
        distorted, params = apply_exposure(image, rng, mode="under")
        return distorted, {"type": variant, "parameters": params}
    if variant == "overexposed":
        distorted, params = apply_exposure(image, rng, mode="over")
        return distorted, {"type": variant, "parameters": params}
    if variant.startswith("jpeg_compression"):
        strength = "heavy" if variant.endswith("heavy") else "light"
        distorted, params = apply_jpeg_compression(image, rng, strength=strength)
        return distorted, {"type": variant, "parameters": params}
    if variant == "partial_crop_light":
        distorted, params = apply_partial_crop(image, rng, strength="light")
        return distorted, {"type": variant, "parameters": params}
    if variant.startswith("mixed_"):
        difficulty = variant.replace("mixed_", "")
        distorted, params = apply_mixed_distortion(image, rng, difficulty=difficulty)
        return distorted, {"type": variant, "parameters": params}
    raise ValueError(f"Unknown variant: {variant}")


def variant_seed(base_seed: int, *parts: str) -> int:
    text = "|".join([str(base_seed), *parts])
    value = 0
    for char in text.encode("utf-8"):
        value = (value * 131 + char) % (2**32)
    return value


def patient_for(instance_index: int) -> Patient:
    return Patient(
        name_en=f"Synthetic Patient {instance_index:03d}",
        name_ar=f"مريض افتراضي {instance_index:03d}",
        date="2026-01-15",
    )


def row_to_ground_truth(row: LabRow, language: str) -> dict[str, str]:
    return {
        "test_name": row.test_name(language),
        "canonical_name": row.canonical_name,
        "test_code": row.test_code,
        "result_value": row.result_value,
        "unit": row.unit,
        "reference_range": row.reference_range,
    }


def make_document_id(report_type: str, language: str, layout: str, instance_index: int, variant: str) -> str:
    return f"{report_type}_{language}_{layout}_{instance_index:03d}_{variant}"


def relative_to_root(path: Path, root: Path) -> str:
    rel = path.resolve().relative_to(root.resolve())
    return rel.as_posix()


def save_image(path: Path, image: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(path), image):
        raise RuntimeError(f"Could not write image: {path}")


def save_image_pdf(path: Path, image: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
    Image.fromarray(rgb).save(path, "PDF", resolution=150.0)


def write_native_pdf(path: Path, *, report_type: str, language: str, layout: str, patient: Patient) -> None:
    if FPDF is None:
        raise RuntimeError("Native text PDF generation requires optional package fpdf.")
    path.parent.mkdir(parents=True, exist_ok=True)
    pdf = FPDF()
    pdf.add_page()
    font_name = "Helvetica"
    if FONT_PATH:
        try:
            pdf.add_font("SyntheticFont", "", FONT_PATH)
            pdf.add_font("SyntheticFont", "B", FONT_PATH)
            font_name = "SyntheticFont"
        except Exception:
            font_name = "Helvetica"
    pdf.set_font(font_name, "B", 16)
    pdf.cell(0, 10, prepare_text_for_pdf(REPORT_TITLES[(report_type, language)]), align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font(font_name, "", 10)
    pdf.cell(0, 8, prepare_text_for_pdf(patient.name(language)), new_x="LMARGIN", new_y="NEXT")
    for row in REPORT_ROWS[report_type]:
        values = [row.test_name(language), row.result_value, row.unit, row.reference_range]
        pdf.cell(0, 7, prepare_text_for_pdf(" | ".join(values)), new_x="LMARGIN", new_y="NEXT")
    pdf.output(str(path))


def ground_truth_payload(
    *,
    document_id: str,
    report_type: str,
    language: str,
    layout: str,
    variant: str,
    image_path: Path,
    dataset_root: Path,
    patient: Patient,
    distortion: dict[str, Any],
    seed: int,
) -> dict[str, Any]:
    return {
        "document_id": document_id,
        "report_type": report_type,
        "language": language,
        "layout": layout,
        "variant": variant,
        "difficulty": VARIANT_DIFFICULTY[variant],
        "synthetic": True,
        "source_image": relative_to_root(image_path, dataset_root),
        "patient": {"name": patient.name(language), "date": patient.date},
        "columns": REQUIRED_COLUMNS,
        "rows": [row_to_ground_truth(row, language) for row in REPORT_ROWS[report_type]],
        "distortion": distortion,
        "generator": {"seed": seed, "version": GENERATOR_VERSION},
    }


def validate_source_names() -> None:
    names = {row.test_name_en for rows in REPORT_ROWS.values() for row in rows}
    bad = sorted(name for name in names for bad_name in KNOWN_BAD_SOURCE_NAMES if bad_name in name)
    if bad:
        raise ValueError(f"Source data contains known spelling errors: {bad}")


def validate_dataset(root: Path, manifest: dict[str, Any]) -> None:
    ids = set()
    seen_keys = set()
    for entry in manifest["documents"]:
        document_id = entry["document_id"]
        if document_id in ids:
            raise ValueError(f"Duplicate document_id: {document_id}")
        ids.add(document_id)

        key = (entry["report_type"], entry["language"], entry["layout"], entry["instance"], entry["variant"])
        if key in seen_keys:
            raise ValueError(f"Duplicate variant for report/layout/language/instance: {key}")
        seen_keys.add(key)

        for path_key in ["input_path", "ground_truth_path"]:
            rel = Path(entry[path_key])
            if rel.is_absolute() or ".." in rel.parts:
                raise ValueError(f"Unsafe relative path: {entry[path_key]}")
            full_path = root / rel
            if not full_path.exists():
                raise FileNotFoundError(full_path)

        image = cv2.imread(str(root / entry["input_path"]))
        if image is None:
            raise ValueError(f"Image is not readable: {entry['input_path']}")
        height, width = image.shape[:2]
        if width <= 0 or height <= 0:
            raise ValueError(f"Invalid image dimensions: {entry['input_path']}")

        truth = json.loads((root / entry["ground_truth_path"]).read_text(encoding="utf-8"))
        for row in truth["rows"]:
            if set(REQUIRED_COLUMNS) - set(row):
                raise ValueError(f"Ground-truth row missing required keys: {truth['document_id']}")
            if entry["language"] == "ar" and any("\u202e" in str(value) or "\u202d" in str(value) for value in row.values()):
                raise ValueError(f"Arabic ground truth contains visual bidi override characters: {truth['document_id']}")
    validate_source_names()


def generate_dataset(config: GenerationConfig) -> dict[str, Any]:
    validate_source_names()
    output_dir = config.output_dir
    if output_dir.exists():
        if not config.overwrite:
            raise FileExistsError(f"Output directory already exists: {output_dir}")
        shutil.rmtree(output_dir)
    for report_type in config.report_types:
        for language in config.languages:
            (output_dir / "inputs" / report_type / language).mkdir(parents=True, exist_ok=True)
            (output_dir / "ground_truth" / report_type / language).mkdir(parents=True, exist_ok=True)
    (output_dir / "reports" / "native_pdf").mkdir(parents=True, exist_ok=True)
    (output_dir / "reports" / "image_pdf").mkdir(parents=True, exist_ok=True)
    (output_dir / "metadata").mkdir(parents=True, exist_ok=True)

    started_at = datetime.now(timezone.utc).isoformat()
    manifest: dict[str, Any] = {"generator": {"version": GENERATOR_VERSION, "seed": config.seed}, "documents": []}
    failures: list[dict[str, Any]] = []
    pdf_cache: dict[tuple[str, str, str, int], dict[str, str]] = {}
    images_generated = 0
    pdfs_generated = 0

    for report_type in config.report_types:
        for language in config.languages:
            for layout in config.layouts:
                for instance in range(1, config.reports_per_layout + 1):
                    patient = patient_for(instance)
                    clean = render_report_image(
                        report_type=report_type,
                        language=language,
                        layout=layout,
                        patient=patient,
                        width=config.image_width,
                        height=config.image_height,
                    )
                    pdf_key = (report_type, language, layout, instance)
                    pdf_paths: dict[str, str] = {}
                    if config.include_pdf:
                        base_pdf_id = f"{report_type}_{language}_{layout}_{instance:03d}"
                        image_pdf_path = output_dir / "reports" / "image_pdf" / f"{base_pdf_id}.pdf"
                        save_image_pdf(image_pdf_path, clean)
                        pdf_paths["image_pdf_path"] = relative_to_root(image_pdf_path, output_dir)
                        pdfs_generated += 1
                        native_pdf_path = output_dir / "reports" / "native_pdf" / f"{base_pdf_id}.pdf"
                        try:
                            write_native_pdf(native_pdf_path, report_type=report_type, language=language, layout=layout, patient=patient)
                            pdf_paths["native_pdf_path"] = relative_to_root(native_pdf_path, output_dir)
                            pdfs_generated += 1
                        except Exception as exc:
                            failures.append({"document_base": base_pdf_id, "stage": "native_pdf", "error": str(exc)})
                        pdf_cache[pdf_key] = pdf_paths

                    for variant in config.variants:
                        document_id = make_document_id(report_type, language, layout, instance, variant)
                        rng = random.Random(variant_seed(config.seed, document_id))
                        image, distortion = apply_variant(clean, variant, rng)
                        image_path = output_dir / "inputs" / report_type / language / f"{document_id}.png"
                        truth_path = output_dir / "ground_truth" / report_type / language / f"{document_id}.json"
                        save_image(image_path, image)
                        truth = ground_truth_payload(
                            document_id=document_id,
                            report_type=report_type,
                            language=language,
                            layout=layout,
                            variant=variant,
                            image_path=image_path,
                            dataset_root=output_dir,
                            patient=patient,
                            distortion=distortion,
                            seed=config.seed,
                        )
                        truth_path.parent.mkdir(parents=True, exist_ok=True)
                        truth_path.write_text(json.dumps(truth, ensure_ascii=False, indent=2), encoding="utf-8")
                        images_generated += 1
                        entry = {
                            "document_id": document_id,
                            "input_path": relative_to_root(image_path, output_dir),
                            "ground_truth_path": relative_to_root(truth_path, output_dir),
                            "report_type": report_type,
                            "language": language,
                            "layout": layout,
                            "instance": instance,
                            "variant": variant,
                            "difficulty": VARIANT_DIFFICULTY[variant],
                            "synthetic": True,
                            "seed": config.seed,
                            "width": int(image.shape[1]),
                            "height": int(image.shape[0]),
                            **pdf_cache.get(pdf_key, {}),
                        }
                        manifest["documents"].append(entry)

    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    validate_dataset(output_dir, manifest)

    report = {
        "generator_version": GENERATOR_VERSION,
        "started_at": started_at,
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "seed": config.seed,
        "requested_configuration": {
            "languages": config.languages,
            "report_types": config.report_types,
            "layouts": config.layouts,
            "variants": config.variants,
            "reports_per_layout": config.reports_per_layout,
            "image_width": config.image_width,
            "image_height": config.image_height,
            "include_pdf": config.include_pdf,
        },
        "images_generated": images_generated,
        "pdfs_generated": pdfs_generated,
        "counts_by_report_type": dict(Counter(item["report_type"] for item in manifest["documents"])),
        "counts_by_language": dict(Counter(item["language"] for item in manifest["documents"])),
        "counts_by_layout": dict(Counter(item["layout"] for item in manifest["documents"])),
        "counts_by_variant": dict(Counter(item["variant"] for item in manifest["documents"])),
        "failed_generations": failures,
        "output_dir": str(output_dir),
        "validation": {"status": "passed", "document_count": len(manifest["documents"])},
    }
    metadata_dir = output_dir / "metadata"
    metadata_dir.mkdir(parents=True, exist_ok=True)
    report_path = metadata_dir / "generation_report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"manifest": manifest, "generation_report": report}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate deterministic synthetic CBC and diabetes OCR datasets.")
    parser.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--languages", nargs="+", choices=LANGUAGES, default=LANGUAGES)
    parser.add_argument("--report-types", nargs="+", choices=REPORT_TYPES, default=REPORT_TYPES)
    parser.add_argument("--layouts", nargs="+", choices=LAYOUTS, default=LAYOUTS)
    parser.add_argument("--variants", nargs="+", choices=ALL_VARIANTS, default=None)
    parser.add_argument("--all-variants", action="store_true")
    parser.add_argument("--reports-per-layout", type=int, default=1)
    parser.add_argument("--image-width", type=int, default=1000)
    parser.add_argument("--image-height", type=int, default=1300)
    parser.add_argument("--include-pdf", action="store_true")
    parser.add_argument("--overwrite", action="store_true")
    return parser.parse_args()


def config_from_args(args: argparse.Namespace) -> GenerationConfig:
    variants = ALL_VARIANTS if args.all_variants or args.variants is None else args.variants
    if args.reports_per_layout < 1:
        raise ValueError("--reports-per-layout must be at least 1")
    return GenerationConfig(
        output_dir=Path(args.output_dir),
        seed=args.seed,
        languages=list(args.languages),
        report_types=list(args.report_types),
        layouts=list(args.layouts),
        variants=list(variants),
        reports_per_layout=args.reports_per_layout,
        image_width=args.image_width,
        image_height=args.image_height,
        include_pdf=bool(args.include_pdf),
        overwrite=bool(args.overwrite),
    )


def main() -> None:
    config = config_from_args(parse_args())
    result = generate_dataset(config)
    report = result["generation_report"]
    print(f"Synthetic dataset generated: {config.output_dir}")
    print(f"Images: {report['images_generated']}")
    print(f"PDFs: {report['pdfs_generated']}")
    print(f"Documents: {len(result['manifest']['documents'])}")


if __name__ == "__main__":
    main()
