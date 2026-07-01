from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import JSONResponse
from pathlib import Path
import shutil
import uuid
import json

from config.settings import AppSettings
from pipeline import run_pipeline
from ocr.paddle_engine import create_paddle_engine


app = FastAPI(
    title="Medical Lab OCR API",
    description="API لاستقبال صورة ثم معالجتها وإرجاع النتيجة",
    version="1.0.0"
)


UPLOAD_DIR = Path("uploads")
UPLOAD_DIR.mkdir(exist_ok=True)

OUTPUT_DIR = Path("table_row_building_output1")
OUTPUT_DIR.mkdir(exist_ok=True)

ALLOWED_EXTENSIONS = {
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".bmp",
    ".tif",
    ".tiff",
    # ".pdf",  # فعّلها فقط إذا كان pipeline يدعم PDF
}


# إعدادات ثابتة للـ API بدل argparse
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
    تشغيل pipeline على الصورة المرفوعة.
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
        "docs": "http://127.0.0.1:8000/docs"
    }


@app.post("/api/analyze")
async def analyze_file(file: UploadFile = File(...)):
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
                "cells": row.get("cells", {})
            }

            formatted_rows.append(formatted_row)

        return JSONResponse(
            status_code=200,
            content={
                "success": True,
                "filename": original_filename,
                "saved_as": unique_filename,
                "file_path": str(saved_file_path),
                "rows_count": len(formatted_rows),
                "rows": formatted_rows
            }
        )
        return JSONResponse(
            status_code=200,
            content={
                "success": True,
                "filename": original_filename,
                "saved_as": unique_filename,
                "file_path": str(saved_file_path),
                "result": data
            }
        )

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Processing failed: {str(e)}"
        )

    finally:
        file.file.close()