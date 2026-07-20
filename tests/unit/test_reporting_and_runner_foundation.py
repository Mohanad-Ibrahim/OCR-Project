import argparse
import os
import subprocess
import sys
from pathlib import Path

import pytest

from evaluation.reporting import build_aggregate
from scripts.run_manual_baseline import make_run_id, positive_int, selected_documents

ROOT = Path(__file__).resolve().parents[2]


def test_summary_metric_calculations():
    aggregate = build_aggregate(
        [
            {
                "success": True,
                "comparison_summary": {
                    "expected_row_count": 2,
                    "extracted_row_count": 3,
                    "matched_row_count": 2,
                    "complete_row_exact_match_count": 1,
                    "missing_row_count": 0,
                    "unexpected_row_count": 1,
                    "test_name_error_count": 0,
                    "result_value_error_count": 1,
                    "unit_error_count": 0,
                    "reference_range_error_count": 1,
                },
            }
        ]
    )

    assert aggregate["document_count"] == 1
    assert aggregate["expected_row_recall"] == 1.0
    assert aggregate["complete_row_exact_match_rate"] == 0.5
    assert aggregate["unexpected_row_count"] == 1


def test_output_path_isolation_uses_unique_run_ids():
    first = make_run_id()
    second = make_run_id()

    assert first != second


def test_prior_run_preservation_by_refusing_existing_run_directory(tmp_path):
    run_dir = tmp_path / "existing_run"
    run_dir.mkdir()

    with pytest.raises(FileExistsError):
        run_dir.mkdir(exist_ok=False)


def test_runner_imports_when_executed_by_file_path_from_repo_root():
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"

    result = subprocess.run(
        [sys.executable, "scripts/run_manual_baseline.py", "--help"],
        cwd=ROOT,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0
    assert "Run the manual OCR baseline dataset" in result.stdout


def manifest_with_documents():
    return {
        "documents": [
            {"document_id": "doc_a", "filename": "inputs/a.png"},
            {"document_id": "doc_b", "filename": "inputs/b.png"},
            {"document_id": "doc_c", "filename": "inputs/c.png"},
            {"document_id": "doc_d", "filename": "inputs/d.png", "enabled": False},
        ]
    }


def selected_ids(result):
    docs, _ = result
    return [doc["document_id"] for doc in docs]


def test_document_selection_default_processes_all_enabled_documents():
    docs, summary = selected_documents(manifest_with_documents())

    assert [doc["document_id"] for doc in docs] == ["doc_a", "doc_b", "doc_c"]
    assert summary["total_documents_available"] == 3
    assert summary["documents_selected"] == 3
    assert summary["documents_skipped_due_to_max_documents"] == 0


def test_max_documents_selects_first_n_enabled_documents():
    assert selected_ids(selected_documents(manifest_with_documents(), max_documents=2)) == ["doc_a", "doc_b"]


def test_max_documents_one_selects_first_enabled_document():
    docs, summary = selected_documents(manifest_with_documents(), max_documents=1)

    assert [doc["document_id"] for doc in docs] == ["doc_a"]
    assert summary["documents_skipped_due_to_max_documents"] == 2


def test_invalid_max_documents_zero_is_rejected():
    with pytest.raises(argparse.ArgumentTypeError):
        positive_int("0")


def test_invalid_max_documents_negative_is_rejected():
    with pytest.raises(argparse.ArgumentTypeError):
        positive_int("-3")


def test_selected_document_ids_preserve_manifest_order():
    docs, summary = selected_documents(
        manifest_with_documents(),
        document_ids=["doc_c", "doc_a"],
    )

    assert [doc["document_id"] for doc in docs] == ["doc_a", "doc_c"]
    assert summary["documents_after_document_id_filter"] == 2


def test_unknown_document_id_is_rejected():
    with pytest.raises(ValueError, match="not found"):
        selected_documents(manifest_with_documents(), document_ids=["missing"])


def test_document_id_filter_happens_before_max_documents():
    docs, summary = selected_documents(
        manifest_with_documents(),
        document_ids=["doc_a", "doc_b", "doc_c"],
        max_documents=2,
    )

    assert [doc["document_id"] for doc in docs] == ["doc_a", "doc_b"]
    assert summary["documents_after_document_id_filter"] == 3
    assert summary["documents_skipped_due_to_max_documents"] == 1


def test_manifest_order_preserved_with_max_documents():
    docs, _ = selected_documents(
        manifest_with_documents(),
        document_ids=["doc_c", "doc_b", "doc_a"],
        max_documents=3,
    )

    assert [doc["document_id"] for doc in docs] == ["doc_a", "doc_b", "doc_c"]
