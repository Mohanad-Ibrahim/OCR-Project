from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from config.settings import AppSettings
from input.pdf_loader import classify_pdf_page, open_validated_pdf
from pipeline import run_pipeline
from runtime_pdf_test_pack.generate_pdf_test_pack import PDF_FILENAMES, generate_pack


PACK_DIR = Path(__file__).resolve().parent
GENERATED_INPUTS_DIR = PACK_DIR / "generated_inputs"
GENERATED_OUTPUTS_DIR = PACK_DIR / "generated_outputs"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate and run the OCR-008 runtime PDF test pack.")
    parser.add_argument("--skip-generate", action="store_true", help="Use existing generated_inputs without regenerating PDFs.")
    parser.add_argument("--lang", default="en", help="PaddleOCR language for scanned PDF pages.")
    parser.add_argument("--only", help="Run one generated PDF by stem, for example native_english_single.")
    parser.add_argument("--continue-on-error", action="store_true", help="Continue after a PDF fails.")
    return parser.parse_args()


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def module_available(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


def load_manifest(input_dir: Path = GENERATED_INPUTS_DIR) -> dict[str, Any]:
    return json.loads((input_dir / "expected_manifest.json").read_text(encoding="utf-8"))


def discover_pdfs(input_dir: Path = GENERATED_INPUTS_DIR) -> list[Path]:
    manifest = load_manifest(input_dir)
    order = [input_dir / name for name in manifest.keys()]
    return [path for path in order if path.exists()]


def output_dir_for_pdf(output_root: Path, pdf_path: Path) -> Path:
    return output_root / pdf_path.stem


def classify_pdf_for_runtime(pdf_path: Path, settings: AppSettings) -> list[dict[str, Any]]:
    with open_validated_pdf(pdf_path, settings) as doc:
        return [classify_pdf_page(page, index + 1) for index, page in enumerate(doc)]


def pdf_requires_paddleocr(page_infos: list[dict[str, Any]]) -> bool:
    return any(page.get("classification") == "scanned_image" for page in page_infos)


def compatible_classification(actual: str | None, expected: str | None) -> bool:
    if expected is None:
        return True
    if actual == expected:
        return True
    if expected == "scanned" and actual == "mixed":
        return True
    if expected == "mixed" and actual in {"mixed", "native_text"}:
        return True
    return False


def page_rows(result: dict[str, Any], page_number: int) -> list[dict[str, Any]]:
    for page in result.get("pages") or []:
        if page.get("page_number") == page_number:
            return page.get("rows") or []
    return []


def compare_to_manifest(pdf_name: str, expected: dict[str, Any], result: dict[str, Any] | None, error: dict[str, Any] | None = None) -> dict[str, Any]:
    if result is None:
        return {
            "pdf_name": pdf_name,
            "label": "NOT_RUN" if error and error.get("not_run") else "FAIL",
            "failures": [] if error and error.get("not_run") else [error or {"message": "No result"}],
            "warnings": [error] if error and error.get("not_run") else [],
        }

    failures: list[str] = []
    warnings: list[str] = []
    pages = result.get("pages") or []
    rows = result.get("rows") or []

    if result.get("page_count") != expected.get("expected_page_count"):
        failures.append(f"Expected page_count {expected.get('expected_page_count')}, got {result.get('page_count')}")

    expected_numbers = list(range(1, int(expected.get("expected_page_count", 0)) + 1))
    actual_numbers = [page.get("page_number") for page in pages]
    if actual_numbers != expected_numbers:
        failures.append(f"Expected 1-based page order {expected_numbers}, got {actual_numbers}")

    if not compatible_classification(result.get("classification"), expected.get("expected_document_classification")):
        failures.append(f"Expected classification {expected.get('expected_document_classification')}, got {result.get('classification')}")

    for index, expected_class in enumerate(expected.get("expected_page_classifications") or []):
        actual_page = pages[index] if index < len(pages) else {}
        if actual_page.get("classification") != expected_class:
            warnings.append(f"Page {index + 1}: expected classification {expected_class}, got {actual_page.get('classification')}")

    for index, accepted_statuses in enumerate(expected.get("expected_page_statuses") or []):
        actual_page = pages[index] if index < len(pages) else {}
        accepted = accepted_statuses if isinstance(accepted_statuses, list) else [accepted_statuses]
        if actual_page.get("status") not in accepted:
            failures.append(f"Page {index + 1}: expected status in {accepted}, got {actual_page.get('status')}")

    min_rows = int(expected.get("expected_min_rows") or 0)
    if len(rows) < min_rows:
        failures.append(f"Expected at least {min_rows} rows, got {len(rows)}")

    row_ids = [row.get("row_id") for row in rows]
    if len(row_ids) != len(set(row_ids)):
        failures.append("Row IDs are not unique.")

    for row in rows:
        if not row.get("page_number"):
            failures.append(f"Row {row.get('row_id')} is missing page_number.")
            break

    for page_number in expected.get("expected_empty_pages") or []:
        if page_rows(result, int(page_number)):
            failures.append(f"Expected no medical rows on empty/non-table page {page_number}.")

    expected_sources = set(expected.get("expected_source_types") or [])
    actual_sources = {row.get("source_type") for row in rows if row.get("source_type")}
    page_sources = {page.get("extraction_strategy") for page in pages if page.get("extraction_strategy")}
    if expected_sources and not expected_sources.intersection(actual_sources | page_sources):
        failures.append(f"Expected one of source types {sorted(expected_sources)}, got rows={sorted(actual_sources)} pages={sorted(page_sources)}")

    label = "FAIL" if failures else ("PARTIAL" if warnings else "PASS")
    return {"pdf_name": pdf_name, "label": label, "failures": failures, "warnings": warnings}


def build_markdown_summary(summary: dict[str, Any]) -> str:
    lines = [
        "# OCR-008 Runtime PDF Test Pack Summary",
        "",
        f"Started: {summary['started_at']}",
        f"Finished: {summary['finished_at']}",
        f"Overall status: {summary['overall_status']}",
        f"Python: `{summary['environment']['python_executable']}`",
        f"PyMuPDF available: {summary['environment']['pymupdf_available']}",
        f"PaddleOCR available: {summary['environment']['paddleocr_available']}",
        "",
        "| PDF | Structural Label | Status | Classification | Quality | Review Items | Top Priority | Pages | Rows |",
        "| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: |",
    ]
    for item in summary["documents"]:
        result = item.get("result") or {}
        document_quality = result.get("document_quality") or {}
        review_queue = result.get("review_queue") or []
        top_item = review_queue[0] if review_queue else {}
        lines.append(
            f"| {item['pdf_name']} | {item['validation']['label']} | {result.get('document_status', item.get('status'))} | "
            f"{result.get('classification', '')} | {document_quality.get('grade', '')} ({document_quality.get('score', '')}) | "
            f"{len(review_queue)} | {top_item.get('priority', '')} | {result.get('page_count', '')} | {len(result.get('rows') or [])} |"
        )
    lines.extend(["", "See `runtime_summary.json` for page-level details."])
    return "\n".join(lines) + "\n"


def result_page_summary(result: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "page_number": page.get("page_number"),
            "classification": page.get("classification"),
            "status": page.get("status"),
            "extraction_strategy": page.get("extraction_strategy"),
            "token_count": page.get("token_count"),
            "row_count": page.get("row_count"),
            "page_quality": page.get("page_quality"),
            "errors": page.get("errors") or [],
        }
        for page in result.get("pages") or []
    ]


def main() -> int:
    args = parse_args()
    if not args.skip_generate:
        generate_pack(PACK_DIR)

    GENERATED_OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    manifest = load_manifest(GENERATED_INPUTS_DIR)
    pdfs = discover_pdfs(GENERATED_INPUTS_DIR)
    if args.only:
        pdfs = [path for path in pdfs if path.stem == args.only]
        if not pdfs:
            print(f"No generated PDF matched --only {args.only}", file=sys.stderr)
            return 2

    environment = {
        "python_executable": sys.executable,
        "pymupdf_available": module_available("pymupdf"),
        "paddleocr_available": module_available("paddleocr"),
        "cpu_only_guidance": "The runtime pack uses AppSettings(device='cpu'). Do not install or modify packages here.",
    }
    print(f"Python executable: {environment['python_executable']}")
    print(f"PyMuPDF available: {environment['pymupdf_available']}")
    print(f"PaddleOCR import available: {environment['paddleocr_available']}")
    print("CPU-only guidance: runner uses device='cpu'.")

    if not environment["pymupdf_available"]:
        print("PyMuPDF is required for OCR-008 PDF runtime tests.", file=sys.stderr)
        return 2

    ocr_engine = None
    documents = []
    exit_code = 0
    started_at = utc_now()

    for pdf_path in pdfs:
        pdf_name = pdf_path.name
        expected = manifest[pdf_name]
        out_dir = output_dir_for_pdf(GENERATED_OUTPUTS_DIR, pdf_path)
        out_dir.mkdir(parents=True, exist_ok=True)
        settings = AppSettings(
            image_path=str(pdf_path),
            output_dir=str(out_dir),
            device="cpu",
            paddle_lang=args.lang,
            use_preprocessing=False,
            preprocessing_step="enhanced",
        )
        item: dict[str, Any] = {
            "pdf_name": pdf_name,
            "input_path": str(pdf_path),
            "output_dir": str(out_dir),
            "status": "NOT_RUN",
            "result": None,
            "pages": [],
        }
        try:
            page_infos = classify_pdf_for_runtime(pdf_path, settings)
            needs_ocr = pdf_requires_paddleocr(page_infos)
            item["preflight_classification"] = page_infos
            if needs_ocr and not environment["paddleocr_available"]:
                error = {"not_run": True, "code": "paddleocr_unavailable", "message": "Scanned PDF pages require PaddleOCR."}
                item["validation"] = compare_to_manifest(pdf_name, expected, None, error)
                documents.append(item)
                print(f"NOT_RUN {pdf_name}: PaddleOCR unavailable for scanned pages.")
                continue
            if needs_ocr and ocr_engine is None:
                from ocr.paddle_engine import create_paddle_engine

                ocr_engine = create_paddle_engine(settings)
            result = run_pipeline(settings, ocr=ocr_engine)
            item["status"] = result.get("document_status", "success")
            item["result"] = {
                "document_status": result.get("document_status"),
                "classification": result.get("classification"),
                "page_count": result.get("page_count"),
                "successful_page_count": result.get("successful_page_count"),
                "failed_page_count": result.get("failed_page_count"),
                "rows": result.get("rows") or [],
                "document_quality": result.get("document_quality"),
                "review_queue": result.get("review_queue") or [],
                "highest_priority_review_item": (result.get("review_queue") or [None])[0],
                "output_paths": {
                    "json": str(out_dir / "table_rows_result.json"),
                    "html": str(out_dir / "table_rows_result.html"),
                    "tokens": str(out_dir / "ocr_tokens.json"),
                },
            }
            item["pages"] = result_page_summary(result)
            item["validation"] = compare_to_manifest(pdf_name, expected, result)
            print(f"{item['validation']['label']} {pdf_name}: {item['status']}")
        except Exception as exc:
            error = {"code": type(exc).__name__, "message": str(exc)}
            item["status"] = "FAIL"
            item["validation"] = compare_to_manifest(pdf_name, expected, None, error)
            documents.append(item)
            print(f"FAIL {pdf_name}: {type(exc).__name__}: {exc}")
            exit_code = 1
            if not args.continue_on_error:
                break
            continue
        documents.append(item)
        if item["validation"]["label"] == "FAIL":
            exit_code = 1
            if not args.continue_on_error:
                break

    labels = [item.get("validation", {}).get("label") for item in documents]
    overall_status = "FAIL" if "FAIL" in labels else ("PARTIAL" if any(label in {"PARTIAL", "NOT_RUN"} for label in labels) else "PASS")
    summary = {
        "started_at": started_at,
        "finished_at": utc_now(),
        "overall_status": overall_status,
        "environment": environment,
        "documents": documents,
    }
    (GENERATED_OUTPUTS_DIR / "runtime_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    (GENERATED_OUTPUTS_DIR / "RUNTIME_SUMMARY.md").write_text(build_markdown_summary(summary), encoding="utf-8")
    print(f"Runtime summary: {GENERATED_OUTPUTS_DIR / 'RUNTIME_SUMMARY.md'}")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
