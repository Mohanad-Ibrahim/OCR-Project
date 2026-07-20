from __future__ import annotations

import argparse
import json
import platform
import sys
import traceback
import uuid
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from config.settings import AppSettings
from evaluation.baseline_comparator import compare_extraction
from evaluation.reporting import build_aggregate, render_human_review, write_json, write_summary
from ocr.paddle_engine import create_paddle_engine
from pipeline import run_pipeline


DEFAULT_DOCUMENTS = ["renal_01", "cbc_01", "cbc_02", "cbc_03"]


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def make_run_id() -> str:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"{stamp}_{uuid.uuid4().hex[:8]}"


def positive_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("--max-documents must be a positive integer") from exc
    if parsed <= 0:
        raise argparse.ArgumentTypeError("--max-documents must be a positive integer")
    return parsed


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the manual OCR baseline dataset with isolated outputs.")
    parser.add_argument("--dataset-dir", default="manual_dataset")
    parser.add_argument("--output-root", default="manual_baseline_output")
    parser.add_argument("--lang", default="ar")
    parser.add_argument("--preprocessing-step", default="enhanced")
    parser.add_argument("--min-match-score", type=float, default=0.78)
    parser.add_argument("--y-tolerance", type=int, default=18)
    parser.add_argument("--document", choices=DEFAULT_DOCUMENTS)
    parser.add_argument("--document-id", action="append", default=[], help="Process one exact document ID. Repeatable.")
    parser.add_argument("--max-documents", type=positive_int, help="Process only the first N selected enabled documents.")
    parser.add_argument("--continue-on-error", action="store_true")
    return parser.parse_args()


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def load_manifest(dataset_dir: Path) -> dict[str, Any]:
    return load_json(dataset_dir / "manifest.json")


def is_enabled_document(document: dict[str, Any]) -> bool:
    return document.get("enabled", True) is not False


def selected_documents(
    manifest: dict[str, Any],
    document_id: str | None = None,
    document_ids: list[str] | None = None,
    max_documents: int | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    docs = [doc for doc in manifest.get("documents", []) if is_enabled_document(doc)]
    total_available = len(docs)

    requested_ids = list(document_ids or [])
    if document_id is not None:
        requested_ids.append(document_id)

    if requested_ids:
        requested = set(requested_ids)
        known = {doc.get("document_id") for doc in docs}
        unknown = sorted(requested - known)
        if unknown:
            raise ValueError(f"Document ID(s) not found in manifest: {', '.join(unknown)}")
        docs = [doc for doc in docs if doc.get("document_id") in requested]

    selected_before_max = len(docs)
    skipped_due_to_max = 0
    if max_documents is not None:
        skipped_due_to_max = max(0, len(docs) - max_documents)
        docs = docs[:max_documents]

    selection_summary = {
        "total_documents_available": total_available,
        "documents_selected": len(docs),
        "documents_skipped_due_to_max_documents": skipped_due_to_max,
        "document_id_filter": requested_ids,
        "documents_after_document_id_filter": selected_before_max,
        "max_documents": max_documents,
    }
    return docs, selection_summary


def list_output_files(directory: Path) -> list[str]:
    if not directory.exists():
        return []
    return [
        str(path.relative_to(directory)).replace("\\", "/")
        for path in sorted(directory.rglob("*"))
        if path.is_file()
    ]


def read_tokens_count(output_dir: Path) -> int | None:
    tokens_path = output_dir / "ocr_tokens.json"
    if not tokens_path.exists():
        return None
    try:
        tokens = load_json(tokens_path)
    except Exception:
        return None
    return len(tokens) if isinstance(tokens, list) else None


def document_input_path(dataset_dir: Path, document: dict[str, Any]) -> Path:
    relative_path = document.get("filename") or document.get("input_path")
    if not relative_path:
        raise ValueError(f"Document manifest entry is missing filename/input_path: {document.get('document_id')}")
    return dataset_dir / relative_path


def document_ground_truth_path(dataset_dir: Path, document: dict[str, Any]) -> Path:
    relative_path = document.get("ground_truth_path")
    if relative_path:
        return dataset_dir / relative_path
    return dataset_dir / "ground_truth" / f"{document.get('document_id')}.json"


def build_settings(
    *,
    image_path: Path,
    output_dir: Path,
    args: argparse.Namespace,
) -> AppSettings:
    return AppSettings(
        image_path=str(image_path),
        output_dir=str(output_dir),
        device="cpu",
        paddle_lang=args.lang,
        min_match_score=args.min_match_score,
        y_tolerance=args.y_tolerance,
        draw_column_bounds=True,
        draw_row_boxes=True,
        use_preprocessing=True,
        preprocessing_step=args.preprocessing_step,
        save_debug_images=False,
    )


def empty_metadata(document: dict[str, Any], input_path: Path, output_dir: Path, args: argparse.Namespace) -> dict[str, Any]:
    return {
        "document_id": document.get("document_id"),
        "original_filename": document.get("filename"),
        "input_path": str(input_path),
        "output_dir": str(output_dir),
        "start_time": None,
        "end_time": None,
        "duration_seconds": None,
        "python_version": sys.version,
        "platform": platform.platform(),
        "configured_device": "cpu",
        "configured_language": args.lang,
        "preprocessing_step": args.preprocessing_step,
        "min_match_score": args.min_match_score,
        "y_tolerance": args.y_tolerance,
        "success": False,
        "token_count": None,
        "header_detected": None,
        "reconstructed_line_count": None,
        "extracted_row_count": None,
        "output_files": [],
        "error_type": None,
        "error_message": None,
        "annotated_columns_path": None,
        "annotated_rows_path": None,
        "annotated_columns_and_rows_path": None,
        "preprocessing_output_dir": None,
    }


def run_one_document(
    *,
    document: dict[str, Any],
    dataset_dir: Path,
    run_dir: Path,
    args: argparse.Namespace,
    ocr_engine: Any,
) -> dict[str, Any]:
    document_id = document["document_id"]
    output_dir = run_dir / document_id
    output_dir.mkdir(parents=True, exist_ok=False)

    input_path = document_input_path(dataset_dir, document)
    ground_truth_path = document_ground_truth_path(dataset_dir, document)
    ground_truth = load_json(ground_truth_path)
    metadata = empty_metadata(document, input_path, output_dir, args)

    extracted_result: dict[str, Any] | None = None
    comparison_report: dict[str, Any] | None = None

    metadata["start_time"] = utc_now()
    start = perf_counter()

    try:
        if not input_path.exists():
            raise FileNotFoundError(f"Missing input image: {input_path}")

        settings = build_settings(image_path=input_path, output_dir=output_dir, args=args)
        extracted_result = run_pipeline(settings, ocr=ocr_engine)

        metadata["success"] = True
        metadata["token_count"] = read_tokens_count(output_dir)
        header_detection = extracted_result.get("header_detection", {}) or {}
        metadata["header_detected"] = bool(header_detection.get("found"))
        metadata["reconstructed_line_count"] = len(header_detection.get("lines", []) or [])
        metadata["extracted_row_count"] = len(extracted_result.get("rows", []) or [])
        metadata["validation_summary"] = extracted_result.get("validation_summary")
        write_json(output_dir / "extracted_result.json", extracted_result)

    except Exception as exc:
        metadata["success"] = False
        metadata["error_type"] = type(exc).__name__
        metadata["error_message"] = str(exc)
        (output_dir / "runtime_error.txt").write_text(
            "".join(traceback.format_exception(type(exc), exc, exc.__traceback__)),
            encoding="utf-8",
        )

    finally:
        metadata["end_time"] = utc_now()
        metadata["duration_seconds"] = round(perf_counter() - start, 4)

    comparison_report = compare_extraction(extracted_result or [], ground_truth)
    write_json(output_dir / "comparison_report.json", comparison_report)

    metadata["output_files"] = list_output_files(output_dir)
    write_json(output_dir / "run_metadata.json", metadata)

    human_review = render_human_review(
        document=document,
        run_metadata=metadata,
        extracted_result=extracted_result,
        comparison_report=comparison_report,
        ground_truth=ground_truth,
    )
    (output_dir / "HUMAN_REVIEW.md").write_text(human_review, encoding="utf-8")

    metadata["comparison_summary"] = comparison_report["summary"]
    return metadata


def main() -> int:
    args = parse_args()
    dataset_dir = Path(args.dataset_dir)
    output_root = Path(args.output_root)
    manifest = load_manifest(dataset_dir)
    try:
        docs, selection_summary = selected_documents(
            manifest,
            document_id=args.document,
            document_ids=args.document_id,
            max_documents=args.max_documents,
        )
    except ValueError as exc:
        print(f"CLI error: {exc}", file=sys.stderr)
        return 2

    run_id = make_run_id()
    run_dir = output_root / run_id
    run_dir.mkdir(parents=True, exist_ok=False)

    started_at = utc_now()
    print(f"Manual baseline run: {run_id}")
    print(f"Output directory: {run_dir}")
    print(f"Total documents available: {selection_summary['total_documents_available']}")
    print(f"Documents selected: {selection_summary['documents_selected']}")
    print(f"Documents skipped due to --max-documents: {selection_summary['documents_skipped_due_to_max_documents']}")
    print("Creating PaddleOCR engine once with CPU mode...")
    engine_settings = AppSettings(device="cpu", paddle_lang=args.lang)
    ocr_engine = create_paddle_engine(engine_settings)

    document_summaries: list[dict[str, Any]] = []
    exit_code = 0

    for document in docs:
        document_id = document["document_id"]
        print(f"\nProcessing document: {document_id}")
        try:
            result = run_one_document(
                document=document,
                dataset_dir=dataset_dir,
                run_dir=run_dir,
                args=args,
                ocr_engine=ocr_engine,
            )
            document_summaries.append(result)
            if not result.get("success"):
                exit_code = 1
                print(f"Document failed: {document_id}: {result.get('error_message')}")
                if not args.continue_on_error:
                    break
        except Exception as exc:
            exit_code = 1
            print(f"Fatal document runner error for {document_id}: {exc}")
            if not args.continue_on_error:
                break

    finished_at = utc_now()
    summary = {
        "run_id": run_id,
        "started_at": started_at,
        "finished_at": finished_at,
        "dataset_dir": str(dataset_dir),
        "output_root": str(output_root),
        "run_dir": str(run_dir),
        "configured_device": "cpu",
        "configured_language": args.lang,
        "preprocessing_step": args.preprocessing_step,
        "min_match_score": args.min_match_score,
        "y_tolerance": args.y_tolerance,
        "document_selection": selection_summary,
        "documents": document_summaries,
        "aggregate": build_aggregate(document_summaries),
    }
    write_summary(run_dir, summary)

    print(f"\nSummary written to: {run_dir / 'SUMMARY.md'}")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
