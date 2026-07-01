from html import escape
from pathlib import Path
from typing import Any


def full_result_to_html_table(full_result: dict[str, Any], output_path: str | Path) -> Path:
    """
    يأخذ full_result الناتج من run_pipeline
    ويحوله إلى ملف HTML يحتوي جدول مقروء للتحاليل.
    """

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    rows = full_result.get("rows", [])
    input_path = full_result.get("input_path", "")

    html_rows = []

    for row in rows:
        cells = row.get("cells", {})

        html_rows.append(
            f"""
            <tr>
                <td>{escape(str(row.get("row_id", "")))}</td>
                <td>{escape(str(cells.get("test_name") or ""))}</td>
                <td>{escape(str(cells.get("result_value") or ""))}</td>
                <td>{escape(str(cells.get("unit") or ""))}</td>
                <td>{escape(str(cells.get("reference_range") or ""))}</td>
                <td>{escape(str(cells.get("flag") or ""))}</td>
                <td>{escape(str(row.get("avg_confidence") or ""))}</td>
                <td>{escape(str(row.get("raw_text") or ""))}</td>
            </tr>
            """
        )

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
    </style>
</head>

<body>
    <h1>Lab OCR Extracted Table</h1>

    <div class="info">
        <strong>Input file:</strong> {escape(str(input_path))}<br>
        <strong>Total rows:</strong> {len(rows)}
    </div>

    <table>
        <thead>
            <tr>
                <th>Row ID</th>
                <th>Test Name</th>
                <th>Result</th>
                <th>Unit</th>
                <th>Reference Range</th>
                <th>Flag</th>
                <th>OCR Confidence</th>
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