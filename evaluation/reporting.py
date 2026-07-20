from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def write_json(path: str | Path, data: Any) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def render_summary_markdown(summary: dict[str, Any]) -> str:
    documents = summary.get("documents", [])
    lines = [
        "# Manual Baseline Summary",
        "",
        f"- Run ID: `{summary.get('run_id')}`",
        f"- Started: `{summary.get('started_at')}`",
        f"- Finished: `{summary.get('finished_at')}`",
        f"- Output root: `{summary.get('output_root')}`",
        "",
    ]

    selection = summary.get("document_selection") or {}
    if selection:
        lines.extend(
            [
                "## Document Selection",
                "",
                f"- total_documents_available: `{selection.get('total_documents_available')}`",
                f"- documents_selected: `{selection.get('documents_selected')}`",
                f"- documents_skipped_due_to_max_documents: `{selection.get('documents_skipped_due_to_max_documents')}`",
                "",
            ]
        )

    lines.extend(
        [
        "## Aggregate Totals",
        "",
        ]
    )

    aggregate = summary.get("aggregate", {})
    for key in [
        "document_count",
        "successful_documents",
        "failed_documents",
        "expected_row_count",
        "extracted_row_count",
        "matched_row_count",
        "complete_row_exact_match_count",
        "missing_row_count",
        "unexpected_row_count",
        "test_name_exact_match_rate",
        "result_value_exact_match_rate",
        "unit_exact_match_rate",
        "reference_range_exact_match_rate",
        "complete_row_exact_match_rate",
        "expected_row_recall",
        "unexpected_row_count",
    ]:
        lines.append(f"- {key}: `{aggregate.get(key)}`")

    lines.extend(
        [
            "",
            "## Per-Document Metrics",
            "",
            "| document_id | success | tokens | header | expected | extracted | matched | complete | test errors | result errors | unit errors | range errors | missing | unexpected | duration_sec |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
    )

    for doc in documents:
        metrics = doc.get("comparison_summary", {}) or {}
        lines.append(
            "| {document_id} | {success} | {token_count} | {header_detected} | {expected} | {extracted} | {matched} | {complete} | {test_errors} | {result_errors} | {unit_errors} | {range_errors} | {missing} | {unexpected} | {duration} |".format(
                document_id=doc.get("document_id"),
                success=doc.get("success"),
                token_count=doc.get("token_count"),
                header_detected=doc.get("header_detected"),
                expected=metrics.get("expected_row_count"),
                extracted=metrics.get("extracted_row_count"),
                matched=metrics.get("matched_row_count"),
                complete=metrics.get("complete_row_exact_match_count"),
                test_errors=metrics.get("test_name_error_count"),
                result_errors=metrics.get("result_value_error_count"),
                unit_errors=metrics.get("unit_error_count"),
                range_errors=metrics.get("reference_range_error_count"),
                missing=metrics.get("missing_row_count"),
                unexpected=metrics.get("unexpected_row_count"),
                duration=doc.get("duration_seconds"),
            )
        )

    return "\n".join(lines) + "\n"


def build_aggregate(document_summaries: list[dict[str, Any]]) -> dict[str, Any]:
    comparison_summaries = [doc.get("comparison_summary", {}) or {} for doc in document_summaries]
    expected = sum(int(item.get("expected_row_count") or 0) for item in comparison_summaries)
    matched = sum(int(item.get("matched_row_count") or 0) for item in comparison_summaries)
    complete = sum(int(item.get("complete_row_exact_match_count") or 0) for item in comparison_summaries)
    result_matches = sum(
        int((item.get("matched_row_count") or 0) - (item.get("result_value_error_count") or 0))
        for item in comparison_summaries
    )
    unit_matches = sum(
        int((item.get("matched_row_count") or 0) - (item.get("unit_error_count") or 0))
        for item in comparison_summaries
    )
    range_matches = sum(
        int((item.get("matched_row_count") or 0) - (item.get("reference_range_error_count") or 0))
        for item in comparison_summaries
    )
    test_matches = sum(
        int((item.get("matched_row_count") or 0) - (item.get("test_name_error_count") or 0))
        for item in comparison_summaries
    )

    def rate(value: int, denominator: int) -> float | None:
        if denominator == 0:
            return None
        return round(value / denominator, 4)

    aggregate = {
        "document_count": len(document_summaries),
        "successful_documents": sum(1 for doc in document_summaries if doc.get("success")),
        "failed_documents": sum(1 for doc in document_summaries if not doc.get("success")),
        "expected_row_count": expected,
        "extracted_row_count": sum(int(item.get("extracted_row_count") or 0) for item in comparison_summaries),
        "matched_row_count": matched,
        "complete_row_exact_match_count": complete,
        "missing_row_count": sum(int(item.get("missing_row_count") or 0) for item in comparison_summaries),
        "unexpected_row_count": sum(int(item.get("unexpected_row_count") or 0) for item in comparison_summaries),
        "test_name_exact_match_rate": rate(test_matches, expected),
        "result_value_exact_match_rate": rate(result_matches, expected),
        "unit_exact_match_rate": rate(unit_matches, expected),
        "reference_range_exact_match_rate": rate(range_matches, expected),
        "complete_row_exact_match_rate": rate(complete, expected),
        "expected_row_recall": rate(matched, expected),
    }
    validation_totals: dict[str, int] = {}
    for doc in document_summaries:
        for key, value in (doc.get("validation_summary") or {}).items():
            if isinstance(value, int):
                validation_totals[key] = validation_totals.get(key, 0) + value
    if validation_totals:
        aggregate["validation"] = validation_totals
    return aggregate


def write_summary(run_dir: str | Path, summary: dict[str, Any]) -> tuple[Path, Path]:
    run_dir = Path(run_dir)
    json_path = write_json(run_dir / "summary.json", summary)
    md_path = run_dir / "SUMMARY.md"
    md_path.write_text(render_summary_markdown(summary), encoding="utf-8")
    return md_path, json_path


def render_human_review(
    *,
    document: dict[str, Any],
    run_metadata: dict[str, Any],
    extracted_result: dict[str, Any] | None,
    comparison_report: dict[str, Any] | None,
    ground_truth: dict[str, Any],
) -> str:
    header = (extracted_result or {}).get("header_detection", {})
    row_reconstruction = (extracted_result or {}).get("row_reconstruction") or {}
    columns = header.get("columns", {}) if isinstance(header, dict) else {}
    rows = (extracted_result or {}).get("rows", []) if extracted_result else []
    tokens = []
    for line in ((header or {}).get("lines", []) if isinstance(header, dict) else []):
        text = line.get("text")
        if text:
            tokens.append(text)

    expected_rows = []
    for page in ground_truth.get("pages", []):
        for section in page.get("table_sections", []):
            for row in section.get("rows", []):
                expected_rows.append(row.get("test_name_canonical") or row.get("test_name_raw"))

    comparison_report = comparison_report or {"rows": [], "missing_rows": [], "unexpected_rows": []}

    lines = [
        f"# Human Review - {document.get('document_id')}",
        "",
        f"- Source image path: `{run_metadata.get('input_path')}`",
        f"- Success: `{run_metadata.get('success')}`",
        f"- Detected header text: `{(header.get('header_line') or {}).get('text') if isinstance(header, dict) else None}`",
        f"- Annotated columns image: `{run_metadata.get('annotated_columns_path') or 'disabled'}`",
        f"- Annotated rows image: `{run_metadata.get('annotated_rows_path') or 'disabled'}`",
        f"- Combined annotated image: `{run_metadata.get('annotated_columns_and_rows_path') or 'disabled'}`",
        f"- Preprocessing output directory: `{run_metadata.get('preprocessing_output_dir')}`",
        "",
        "## Detected Columns",
        "",
    ]

    if columns:
        for key, value in columns.items():
            lines.append(f"- {key}: matched `{value.get('matched_text')}`, x_center `{value.get('x_center')}`")
    else:
        lines.append("- No detected columns available.")

    lines.extend(["", "## Expected Rows", ""])
    lines.extend([f"- {row}" for row in expected_rows] or ["- No expected rows recorded."])

    lines.extend(["", "## Row Reconstruction", ""])
    if row_reconstruction:
        for key in [
            "physical_line_count",
            "final_logical_row_count",
            "merged_row_count",
            "consumed_continuation_line_count",
        ]:
            lines.append(f"- {key}: `{row_reconstruction.get(key)}`")
    else:
        lines.append("- No row reconstruction metadata available.")

    lines.extend(["", "## Extracted Rows", ""])
    if rows:
        for row in rows:
            cells = row.get("cells", {})
            validation = row.get("validation") or {}
            lines.append(f"- row {row.get('row_id')}: {cells} review `{validation.get('review_status')}` warnings `{validation.get('validation_warnings')}`")
    else:
        lines.append("- No extracted rows.")

    lines.extend(["", "## Merged Logical Rows", ""])
    merged_rows = [row for row in rows if (row.get("merge_metadata") or {}).get("was_merged")]
    if merged_rows:
        for row in merged_rows:
            cells = row.get("cells", {})
            meta = row.get("merge_metadata") or {}
            lines.append(
                "- row {row_id}: `{name}` from lines `{indices}` reason `{reason}` originals `{texts}`".format(
                    row_id=row.get("row_id"),
                    name=cells.get("test_name"),
                    indices=meta.get("merged_line_indices"),
                    reason=meta.get("merge_reason"),
                    texts=meta.get("original_line_texts"),
                )
            )
    else:
        lines.append("- None recorded.")

    lines.extend(["", "## Mismatched Rows", ""])
    mismatches = [row for row in comparison_report.get("rows", []) if row.get("complete_row_status") != "match"]
    lines.extend([f"- {row}" for row in mismatches] or ["- None recorded."])

    lines.extend(["", "## Missing Rows", ""])
    lines.extend([f"- {row}" for row in comparison_report.get("missing_rows", [])] or ["- None recorded."])

    lines.extend(["", "## Unexpected Rows", ""])
    lines.extend([f"- {row}" for row in comparison_report.get("unexpected_rows", [])] or ["- None recorded."])

    lines.extend(["", "## Raw OCR Text", ""])
    lines.extend([f"- {text}" for text in tokens] or ["- No line text available."])

    lines.extend(["", "## Normalized Output", ""])
    lines.extend([f"- row {row.get('row_id')}: {row.get('cells', {})}" for row in rows] or ["- No normalized rows available."])

    lines.extend(["", "## Fields Requiring Manual Confirmation", ""])
    pending = []
    for page in ground_truth.get("pages", []):
        for section in page.get("table_sections", []):
            for row in section.get("rows", []):
                if row.get("needs_manual_confirmation"):
                    pending.append(row)
    lines.extend([f"- {row.get('row_id')}: {row.get('reviewer_notes')}" for row in pending] or ["- None flagged in ground truth."])

    lines.extend(
        [
            "",
            "## Reviewer Checklist",
            "",
            "- Did preprocessing improve readability?",
            "- Is header detection correct?",
            "- Do column boundaries align?",
            "- Did section headings become rows?",
            "- Were multi-line tests split?",
            "- Did result values shift to the wrong row?",
            "- Did units shift to the wrong row?",
            "- Did reference ranges shift to the wrong row?",
            "- Did test-name normalization change a correct OCR name incorrectly?",
            "- Did watermark or noise produce false tokens?",
        ]
    )

    return "\n".join(lines) + "\n"
