from fastapi import FastAPI, UploadFile, File, HTTPException, Form
from fastapi.responses import JSONResponse
from pathlib import Path
import shutil
import uuid
import json

from config.settings import AppSettings
from pipeline import run_pipeline
from ocr.paddle_engine import create_paddle_engine

from adapters.kbs_adapter import rows_to_kbs_payload


app = FastAPI(
    title="Medical Lab OCR API",
    description="API لاستقبال صورة تحليل مخبري ثم معالجتها وإرجاع نتيجة مناسبة للـ KBS",
    version="1.0.0"
)


UPLOAD_DIR = Path("uploads")
UPLOAD_DIR.mkdir(exist_ok=True)

OUTPUT_DIR = Path("table_row_building_output1")
OUTPUT_DIR.mkdir(exist_ok=True)


# عدّل هذا المسار حسب مكان مشروع الـ KBS عندك
# إذا كان ترتيب المشاريع:
# parent_folder/
# ├── OCR-Project/
# └── medical_expert_system/
# فالمسار التالي صحيح
KBS_TESTS_PATH = Path("../medical_expert_system/knowledge_base/tests.json")


ALLOWED_EXTENSIONS = {
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".bmp",
    ".tif",
    ".tiff",
    # ".pdf",  # فعّلها فقط إذا كان pipeline يدعم PDF عندك
}


BASE_SETTINGS = AppSettings(
    image_path="",
    output_dir=str(OUTPUT_DIR),
    device="cpu",
    paddle_lang="ar",
    min_match_score=0.78,
    y_tolerance=18,
    draw_column_bounds=True,
    draw_row_boxes=True,
)


# إنشاء OCR Engine مرة واحدة فقط بدل إنشائه مع كل request
OCR_ENGINE = create_paddle_engine(BASE_SETTINGS)


def load_kbs_tests() -> dict:
    """
    تحميل ملف tests.json من مشروع الـ KBS.
    هذا الملف يحتوي أسماء التحاليل والـ aliases الخاصة بها.
    """
    if not KBS_TESTS_PATH.exists():
        raise FileNotFoundError(
            f"KBS tests.json not found at: {KBS_TESTS_PATH.resolve()}"
        )

    with KBS_TESTS_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


def make_json_serializable(obj):
    """
    يحول أي ناتج من pipeline إلى شكل قابل للإرجاع كـ JSON.
    مفيد إذا كان الناتج يحتوي Path أو numpy types أو objects غير قابلة للتحويل مباشرة.
    """
    try:
        import numpy as np

        if isinstance(obj, np.integer):
            return int(obj)

        if isinstance(obj, np.floating):
            return float(obj)

        if isinstance(obj, np.ndarray):
            return obj.tolist()

    except ImportError:
        pass

    if isinstance(obj, Path):
        return str(obj)

    if isinstance(obj, dict):
        return {
            str(key): make_json_serializable(value)
            for key, value in obj.items()
        }

    if isinstance(obj, list):
        return [make_json_serializable(item) for item in obj]

    if isinstance(obj, tuple):
        return [make_json_serializable(item) for item in obj]

    if hasattr(obj, "__dict__"):
        return make_json_serializable(obj.__dict__)

    try:
        json.dumps(obj)
        return obj
    except TypeError:
        return str(obj)


def extract(image_path: str) -> dict:
    """
    تشغيل OCR pipeline على الصورة المرفوعة.
    """
    settings = AppSettings(
        image_path=image_path,
        output_dir=str(OUTPUT_DIR),
        device="cpu",
        paddle_lang="ar",
        min_match_score=0.78,
        y_tolerance=18,
        draw_column_bounds=True,
        draw_row_boxes=True,
    )

    full_result = run_pipeline(settings, ocr=OCR_ENGINE)

    return make_json_serializable(full_result)


@app.get("/")
def home():
    return {
        "message": "Medical Lab OCR API is running",
        "docs": "http://127.0.0.1:8000/docs",
        "endpoint": "/api/analyze"
    }


@app.post("/api/analyze")
async def analyze_file(
    file: UploadFile = File(...),
    sex: str = Form("female"),
    age: float | None = Form(None),
):
    """
    يستقبل صورة تحليل مخبري، يشغل OCR، ثم يحول النتيجة إلى payload مناسب للـ KBS.

    Parameters:
    - file: صورة التحليل
    - sex: male أو female
    - age: عمر المريض، اختياري

    Response يحتوي:
    - ocr: الصفوف الخام المستخرجة من OCR
    - kbs_payload: الشكل الجاهز للإرسال إلى KBS
    - mapping: تفاصيل التحاليل التي تم ربطها أو لم يتم ربطها
    """

    original_filename = file.filename

    if not original_filename:
        raise HTTPException(
            status_code=400,
            detail="No file uploaded"
        )

    file_extension = Path(original_filename).suffix.lower()

    if file_extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type: {file_extension}"
        )

    if sex not in {"male", "female"}:
        raise HTTPException(
            status_code=400,
            detail="sex must be either 'male' or 'female'"
        )

    unique_filename = f"{uuid.uuid4()}{file_extension}"
    saved_file_path = UPLOAD_DIR / unique_filename

    try:
        with saved_file_path.open("wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        data = extract(str(saved_file_path))

        rows = data.get("rows", [])

        formatted_rows = []

        for row in rows:
            formatted_row = {
                "row_id": row.get("row_id"),
                "cells": row.get("cells", {}),
                "ocr_confidence": row.get("ocr_confidence"),
            }

            formatted_rows.append(formatted_row)

        kbs_tests = load_kbs_tests()

        adapter_result = rows_to_kbs_payload(
            ocr_rows=formatted_rows,
            kbs_tests=kbs_tests,
            sex=sex,
            age=age,
        )

        kbs_payload = {
            "patient_values": adapter_result["patient_values"],
            "sex": sex,
            "age": age,
        }

        return JSONResponse(
            status_code=200,
            content={
                "success": True,
                "filename": original_filename,
                "saved_as": unique_filename,
                "file_path": str(saved_file_path),

                "ocr": {
                    "rows_count": len(formatted_rows),
                    "rows": formatted_rows,
                },

                "kbs_ready": len(adapter_result["patient_values"]) > 0,
                "kbs_payload": kbs_payload,

                "mapping": {
                    "mapped_count": len(adapter_result["mapped_rows"]),
                    "unmapped_count": len(adapter_result["unmapped_rows"]),
                    "mapped_rows": adapter_result["mapped_rows"],
                    "unmapped_rows": adapter_result["unmapped_rows"],
                    "warnings": adapter_result["warnings"],
                }
            }
        )

    except FileNotFoundError as e:
        raise HTTPException(
            status_code=500,
            detail=str(e)
        )

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Processing failed: {str(e)}"
        )

    finally:
        file.file.close()