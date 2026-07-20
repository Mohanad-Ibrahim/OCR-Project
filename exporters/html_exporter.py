from html import escape
from pathlib import Path
from typing import Any

from layout.text_direction import contains_arabic, dominant_direction


def html_dir(value: str | None) -> str:
    direction = dominant_direction(value)
    return "rtl" if direction in {"rtl", "mixed"} else "ltr"


def dir_attr(value: str | None) -> str:
    return f'dir="{html_dir(value)}"'


def display_test_name(row: dict[str, Any], cells: dict[str, Any], validation: dict[str, Any]) -> str:
    raw_test_name = validation.get("raw_test_name") or row.get("test_name_raw")
    if contains_arabic(raw_test_name):
        return str(raw_test_name)
    return str(cells.get("test_name") or raw_test_name or "")


def full_result_to_html_table(full_result: dict[str, Any], output_path: str | Path) -> Path:
    """
    يأخذ full_result الناتج من run_pipeline
    ويحوله إلى ملف HTML يحتوي جدول مقروء للتحاليل.
    """

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    rows = full_result.get("rows", [])
    pages = full_result.get("pages") or []
    input_path = full_result.get("input_path", "")

    html_rows = []

    def append_row(row):
        cells = row.get("cells", {})
        validation = row.get("validation") or {}
        row_quality = validation.get("row_quality") or {}
        result = validation.get("result") or {}
        unit = validation.get("unit") or {}
        reference_range = validation.get("reference_range") or {}
        warnings = validation.get("validation_warnings") or []
        quality_reasons = [item.get("code") for item in row_quality.get("reasons") or [] if item.get("code")]
        review_status = validation.get("review_status") or ""
        row_class = "needs-review" if review_status == "needs_review" else ""
        row_direction = row.get("direction") or html_dir(row.get("raw_text"))
        row_dir = "rtl" if row_direction in {"rtl", "mixed"} else "ltr"
        test_name_display = display_test_name(row, cells, validation)

        page_cell = f'<td>{escape(str(row.get("page_number") or ""))}</td>' if pages else ""
        html_rows.append(
            f"""
            <tr class="{escape(row_class)}" dir="{escape(str(row_dir))}">
                {page_cell}
                <td>{escape(str(row.get("row_id", "")))}</td>
                <td {dir_attr(test_name_display)}>{escape(test_name_display)}</td>
                <td {dir_attr(cells.get("result_value"))}>{escape(str(cells.get("result_value") or ""))}<br><span class="raw">raw: {escape(str(result.get("raw") or ""))} parsed: {escape(str(result.get("parsed") or ""))} status: {escape(str(result.get("status") or ""))}</span></td>
                <td {dir_attr(cells.get("unit"))}>{escape(str(cells.get("unit") or ""))}<br><span class="raw">raw: {escape(str(unit.get("raw") or ""))} status: {escape(str(unit.get("status") or ""))}</span></td>
                <td {dir_attr(cells.get("reference_range"))}>{escape(str(cells.get("reference_range") or ""))}<br><span class="raw">raw: {escape(str(reference_range.get("raw") or ""))} parsed: {escape(str(reference_range.get("parsed") or ""))} status: {escape(str(reference_range.get("status") or ""))}</span></td>
                <td {dir_attr(cells.get("flag"))}>{escape(str(cells.get("flag") or ""))}</td>
                <td>{escape(str(row.get("avg_confidence") or ""))}</td>
                <td>{escape(str(review_status))}<br><span class="raw">{escape(', '.join(str(item) for item in warnings))}</span></td>
                <td>{escape(str(row_quality.get("grade") or ""))}<br><span class="raw">score: {escape(str(row_quality.get("score") or ""))} priority: {escape(str(row_quality.get("review_priority") or ""))}</span><br><span class="raw">{escape(', '.join(str(item) for item in quality_reasons[:5]))}</span></td>
                <td {dir_attr(row.get("raw_text"))}>{escape(str(row.get("raw_text") or ""))}</td>
            </tr>
            """
        )

    if pages:
        for page in pages:
            html_rows.append(
                f"""
                <tr class="page-break">
                    <td colspan="11">
                        Page {escape(str(page.get("page_number", "")))} -
                        status: {escape(str(page.get("status", "")))} -
                        classification: {escape(str(page.get("classification", "")))}
                        - quality: {escape(str((page.get("page_quality") or {}).get("grade", "")))}
                        ({escape(str((page.get("page_quality") or {}).get("score", "")))})
                        {escape(str((page.get("errors") or [{}])[0].get("code", ""))) if page.get("errors") else ""}
                    </td>
                </tr>
                """
            )
            for row in page.get("rows") or []:
                append_row(row)
    else:
        for row in rows:
            append_row(row)

    page_header = "<th>Page</th>" if pages else ""
    document_summary = ""
    document_quality = full_result.get("document_quality") or {}
    review_queue = full_result.get("review_queue") or []
    quality_summary = f"""
        <strong>Document quality:</strong> {escape(str(document_quality.get("grade") or ""))} ({escape(str(document_quality.get("score") or ""))})<br>
        <strong>Review required:</strong> {escape(str(document_quality.get("review_required") or False))}<br>
        <strong>Review items:</strong> {len(review_queue)}<br>
        """
    if pages:
        document_summary = f"""
        <strong>Document status:</strong> {escape(str(full_result.get("document_status") or ""))}<br>
        <strong>Page count:</strong> {escape(str(full_result.get("page_count") or ""))}<br>
        <strong>Classification:</strong> {escape(str(full_result.get("classification") or ""))}<br>
        """

    html_content = f"""
<!DOCTYPE html>
<html lang="ar">
<head>
    <meta charset="UTF-8">
    <title>Lab OCR Table Result</title>

    <style>
        body {{
            font-family: Arial, sans-serif;
            margin: 30px;
            background: #f7f7f7;
        }}

        h1 {{
            color: #222;
        }}

        .info {{
            margin-bottom: 20px;
            padding: 12px;
            background: white;
            border: 1px solid #ddd;
            border-radius: 8px;
        }}

        table {{
            width: 100%;
            border-collapse: collapse;
            background: white;
        }}

        th {{
            background: #2f5597;
            color: white;
            padding: 10px;
            border: 1px solid #ddd;
            text-align: left;
        }}

        td {{
            padding: 9px;
            border: 1px solid #ddd;
            vertical-align: top;
        }}

        tr:nth-child(even) {{
            background: #f2f2f2;
        }}

        .raw {{
            color: #555;
            font-size: 13px;
        }}

        .needs-review {{
            background: #fff1cc !important;
        }}

        .page-break td {{
            background: #e8eef8;
            font-weight: bold;
            color: #1d3557;
        }}
    </style>
</head>

<body>
    <h1>Lab OCR Extracted Table</h1>

    <div class="info">
        <strong>Input file:</strong> {escape(str(input_path))}<br>
        <strong>Total rows:</strong> {len(rows)}
        <br>{quality_summary}
        <br>{document_summary}
    </div>

    <table>
        <thead>
            <tr>
                {page_header}
                <th>Row ID</th>
                <th>Test Name</th>
                <th>Result</th>
                <th>Unit</th>
                <th>Reference Range</th>
                <th>Flag</th>
                <th>OCR Confidence</th>
                <th>Review</th>
                <th>Quality</th>
                <th>Raw Text</th>
            </tr>
        </thead>

        <tbody>
            {''.join(html_rows)}
        </tbody>
    </table>
</body>
</html>
"""

    output_path.write_text(html_content, encoding="utf-8")
    return output_path
