from __future__ import annotations

import io
from pathlib import Path

import cv2
import numpy as np
import pymupdf

from config.settings import AppSettings
from core.models import OCRToken
from input import pdf_loader
from preprocessing import preprocess_document
from scripts.check_git_readiness import (
    REQUIRED_PATHS,
    is_git_ignored_by_rules,
    load_gitignore_patterns,
    scan_repository,
)


ROOT = Path(__file__).resolve().parents[2]


def write_required_files(root: Path) -> None:
    for relative in REQUIRED_PATHS:
        path = root / relative
        if relative.endswith("/") or "." not in Path(relative).name:
            path.mkdir(parents=True, exist_ok=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("x", encoding="utf-8")


def write_png(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    image = np.full((16, 16, 3), 255, dtype=np.uint8)
    assert cv2.imwrite(str(path), image)


def test_root_gitignore_exists():
    assert (ROOT / ".gitignore").exists()


def test_gitignore_environment_rules():
    patterns = load_gitignore_patterns(ROOT)
    assert is_git_ignored_by_rules(".env", patterns)
    assert not is_git_ignored_by_rules(".env.example", patterns)


def test_gitignore_python_cache_and_virtualenv_rules():
    patterns = load_gitignore_patterns(ROOT)
    assert is_git_ignored_by_rules("__pycache__", patterns)
    assert is_git_ignored_by_rules("pkg/__pycache__", patterns)
    assert is_git_ignored_by_rules(".venv", patterns)
    assert is_git_ignored_by_rules("env311", patterns)


def test_gitignore_runtime_output_rules():
    patterns = load_gitignore_patterns(ROOT)
    assert is_git_ignored_by_rules("runtime_pdf_test_pack/generated_inputs/native.pdf", patterns)
    assert is_git_ignored_by_rules("runtime_api_test_pack/generated_results/summary.json", patterns)
    assert is_git_ignored_by_rules("table_row_building_output1/annotated_rows.png", patterns)


def test_gitignore_image_rules():
    patterns = load_gitignore_patterns(ROOT)
    for name in ["x.png", "x.jpg", "x.jpeg", "x.bmp", "x.tif", "x.tiff", "x.webp", "x.gif"]:
        assert is_git_ignored_by_rules(name, patterns)


def test_gitignore_keeps_required_json_artifacts():
    patterns = load_gitignore_patterns(ROOT)
    assert not is_git_ignored_by_rules("artifacts/openapi.json", patterns)
    assert not is_git_ignored_by_rules("config/api_response_profiles/report.json", patterns)
    assert not is_git_ignored_by_rules("medical_registry/tests.v1.json", patterns)


def test_check_git_readiness_detects_image_file(tmp_path):
    write_required_files(tmp_path)
    write_png(tmp_path / "sample.png")
    report = scan_repository(tmp_path)
    assert "sample.png" in report.images


def test_check_git_readiness_detects_python_cache(tmp_path):
    write_required_files(tmp_path)
    (tmp_path / "pkg" / "__pycache__").mkdir(parents=True)
    report = scan_repository(tmp_path)
    assert "pkg/__pycache__" in report.python_caches


def test_check_git_readiness_detects_local_env_file(tmp_path):
    write_required_files(tmp_path)
    (tmp_path / ".env").write_text("SECRET=x", encoding="utf-8")
    report = scan_repository(tmp_path)
    assert ".env" in report.env_files


def test_check_git_readiness_detects_local_virtualenv(tmp_path):
    write_required_files(tmp_path)
    (tmp_path / ".venv").mkdir()
    report = scan_repository(tmp_path)
    assert ".venv" in report.environments


def test_check_git_readiness_detects_runtime_output(tmp_path):
    write_required_files(tmp_path)
    generated = tmp_path / "runtime_api_test_pack" / "generated_results" / "runtime_api_summary.json"
    generated.parent.mkdir(parents=True, exist_ok=True)
    generated.write_text("{}", encoding="utf-8")
    report = scan_repository(tmp_path)
    assert "runtime_api_test_pack/generated_results/runtime_api_summary.json" in report.generated_outputs


def test_check_git_readiness_detects_large_file(tmp_path):
    write_required_files(tmp_path)
    large = tmp_path / "large.bin"
    large.write_bytes(b"x" * 16)
    report = scan_repository(tmp_path, large_file_bytes=8)
    assert report.large_files == ["large.bin (16 bytes)"]


def test_check_git_readiness_reports_missing_required_file(tmp_path):
    write_required_files(tmp_path)
    (tmp_path / "README.md").unlink()
    report = scan_repository(tmp_path)
    assert "README.md" in report.required_missing


def test_check_git_readiness_passes_on_clean_synthetic_repository(tmp_path):
    write_required_files(tmp_path)
    report = scan_repository(tmp_path)
    assert report.errors == []


def test_generated_test_image_uses_tmp_path(tmp_path):
    image_path = tmp_path / "fixture.png"
    write_png(image_path)
    assert image_path.exists()
    assert ROOT not in image_path.parents


def test_preprocessing_default_does_not_save_intermediate_images(tmp_path):
    source = tmp_path / "source.png"
    write_png(source)
    selected = preprocess_document(str(source), tmp_path / "out", return_step="enhanced")
    pngs = sorted(path.name for path in (tmp_path / "out").glob("*.png"))

    assert selected.name == "preprocessed_for_ocr.png"
    assert pngs == ["preprocessed_for_ocr.png"]
    assert not (tmp_path / "out" / "debug_images").exists()


def test_preprocessing_debug_images_require_explicit_flag(tmp_path):
    source = tmp_path / "source.png"
    write_png(source)
    preprocess_document(str(source), tmp_path / "out", return_step="enhanced", save_debug_images=True)
    assert (tmp_path / "out" / "debug_images" / "00_original.png").exists()


def test_pdf_temporary_page_images_are_cleaned(tmp_path, monkeypatch):
    pdf = tmp_path / "scan.pdf"
    image = np.full((20, 20, 3), 255, dtype=np.uint8)
    ok, encoded = cv2.imencode(".png", image)
    assert ok
    doc = pymupdf.open()
    page = doc.new_page(width=100, height=100)
    page.insert_image(page.rect, stream=encoded.tobytes())
    doc.save(str(pdf))
    doc.close()

    def fake_ocr(path, settings, ocr=None):
        assert Path(path).exists()
        return [OCRToken(text="HGB", bbox=[0, 0, 10, 10], confidence=0.9, cx=5, cy=5)]

    monkeypatch.setattr(pdf_loader, "run_paddle_ocr", fake_ocr)
    settings = AppSettings(image_path=str(pdf), output_dir=str(tmp_path / "out"), use_preprocessing=True)
    with pymupdf.open(str(pdf)) as loaded:
        tokens, _diagnostics, _ocr_image = pdf_loader.render_and_ocr_page(
            page=loaded[0],
            page_number=1,
            settings=settings,
            ocr=object(),
            output_dir=tmp_path / "out" / "pdf_pages",
            page_classification="scanned_image",
            limits=pdf_loader.PdfLimits(render_dpi=72),
        )

    assert len(tokens) == 1
    assert not list((tmp_path / "out").rglob("*.png"))


def test_runtime_pack_generator_source_remains():
    assert (ROOT / "runtime_pdf_test_pack" / "generate_pdf_test_pack.py").exists()
    assert (ROOT / "runtime_api_test_pack" / "run_api_runtime_pack.py").exists()


def test_documentation_links_remain_valid_for_clean_synthetic_repository(tmp_path):
    write_required_files(tmp_path)
    docs = tmp_path / "docs"
    docs.mkdir(exist_ok=True)
    (docs / "guide.md").write_text("[README](../README.md)\n", encoding="utf-8")
    report = scan_repository(tmp_path)
    assert report.broken_doc_links == []


def test_openapi_artifact_remains_present():
    assert (ROOT / "artifacts" / "openapi.json").exists()
