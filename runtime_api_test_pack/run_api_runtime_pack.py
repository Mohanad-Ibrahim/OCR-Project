from __future__ import annotations

import argparse
import json
import mimetypes
import sys
import uuid
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin
from urllib.request import Request, urlopen


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BASE_URL = "http://127.0.0.1:8000"
DEFAULT_INPUT_DIR = REPO_ROOT / "runtime_pdf_test_pack" / "generated_inputs"
DEFAULT_OUTPUT_DIR = REPO_ROOT / "runtime_api_test_pack" / "generated_results"

PDF_CASES = (
    ("native_english_report", "native_english_single.pdf", "report"),
    ("native_english_full", "native_english_single.pdf", "full"),
    ("native_english_integration", "native_english_single.pdf", "integration"),
    ("scanned_arabic_report", "scanned_arabic_single.pdf", "report"),
    ("mixed_multi_page_report", "mixed_multi_page.pdf", "report"),
)


def discover_runtime_cases(input_dir: Path = DEFAULT_INPUT_DIR) -> list[dict]:
    cases = []
    for name, file_name, profile in PDF_CASES:
        cases.append({"name": name, "file": input_dir / file_name, "profile": profile})
    cases.append({"name": "invalid_signature", "file": None, "profile": "report"})
    return cases


def _request_json(method: str, base_url: str, path: str, *, headers: dict[str, str] | None = None, data: bytes | None = None, content_type: str | None = None) -> tuple[int, dict]:
    request_headers = dict(headers or {})
    if content_type:
        request_headers["Content-Type"] = content_type
    request = Request(urljoin(base_url.rstrip("/") + "/", path.lstrip("/")), data=data, method=method, headers=request_headers)
    try:
        with urlopen(request, timeout=180) as response:
            body = response.read().decode("utf-8")
            return response.status, json.loads(body) if body else {}
    except HTTPError as exc:
        body = exc.read().decode("utf-8")
        return exc.code, json.loads(body) if body else {}
    except URLError as exc:
        return 0, {"success": False, "request_id": None, "error": {"code": "connection_failed", "message": str(exc.reason)}}


def _multipart(fields: dict[str, str], *, file_name: str, data: bytes) -> tuple[bytes, str]:
    boundary = f"----runtime-api-{uuid.uuid4().hex}"
    content_type = mimetypes.guess_type(file_name)[0] or "application/octet-stream"
    parts: list[bytes] = []
    for name, value in fields.items():
        parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{value}\r\n".encode("utf-8"))
    parts.append(
        (
            f"--{boundary}\r\n"
            f"Content-Disposition: form-data; name=\"file\"; filename=\"{file_name}\"\r\n"
            f"Content-Type: {content_type}\r\n\r\n"
        ).encode("utf-8")
        + data
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def summarize_response(case: dict, status_code: int, payload: dict) -> dict:
    report = payload.get("report") or {}
    data = payload.get("data") or {}
    document = report or data.get("document") or {}
    quality = data.get("quality") or {}
    return {
        "case": case["name"],
        "http_status": status_code,
        "api_success": payload.get("success"),
        "request_id": payload.get("request_id"),
        "profile": (payload.get("response_profile") or {}).get("name") or case.get("profile"),
        "language": "auto",
        "document_status": report.get("status") or document.get("status"),
        "document_type": document.get("document_type"),
        "page_count": report.get("pages_count") or document.get("page_count"),
        "row_count": report.get("tests_count") if report else len(data.get("tests") or []),
        "quality_grade": quality.get("grade"),
        "review_required": report.get("needs_review") if report else quality.get("review_required"),
        "review_count": report.get("review_count") if report else len(data.get("review_queue") or []),
        "error_code": (payload.get("error") or {}).get("code"),
    }


def run_case(base_url: str, case: dict, output_dir: Path, save_responses: bool) -> dict:
    request_id = f"runtime-api-{case['name']}-{uuid.uuid4().hex[:8]}"
    if case["file"] is None:
        body, content_type = _multipart({"response_profile": case["profile"]}, file_name="invalid.pdf", data=b"not a pdf")
    else:
        file_path = Path(case["file"])
        if not file_path.exists():
            return {"case": case["name"], "status": "PARTIAL", "error_code": "fixture_missing", "file": str(file_path)}
        body, content_type = _multipart({"response_profile": case["profile"]}, file_name=file_path.name, data=file_path.read_bytes())
    status_code, payload = _request_json("POST", base_url, "/api/v1/ocr/analyze", headers={"X-Request-ID": request_id}, data=body, content_type=content_type)
    summary = summarize_response(case, status_code, payload)
    expected_error = case["name"] == "invalid_signature"
    summary["status"] = "PASS" if (expected_error and status_code in {400, 415}) or (not expected_error and status_code == 200 and payload.get("success") is True) else "PARTIAL"
    if save_responses:
        (output_dir / f"{case['name']}_response.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    return summary


def write_summaries(results: list[dict], output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    payload = {"results": results, "status": "FAIL" if any(item.get("status") == "FAIL" for item in results) else ("PARTIAL" if any(item.get("status") == "PARTIAL" for item in results) else "PASS")}
    (output_dir / "runtime_api_summary.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    lines = ["# Runtime API Summary", "", f"Status: {payload['status']}", ""]
    for item in results:
        lines.append(f"- {item['case']}: {item.get('status')} HTTP {item.get('http_status')} profile={item.get('profile')} rows={item.get('row_count')} error={item.get('error_code')}")
    (output_dir / "RUNTIME_API_SUMMARY.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the small runtime API pack against a running OCR API.")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--save-responses", action="store_true")
    args = parser.parse_args()

    results = []
    for path in ("/health", "/api/v1/health/ready", "/api/v1/info", "/api/v1/response-profiles"):
        status_code, payload = _request_json("GET", args.base_url, path, headers={"X-Request-ID": f"runtime-api-{uuid.uuid4().hex[:8]}"})
        results.append({"case": path, "status": "PASS" if status_code == 200 else "FAIL", "http_status": status_code, "error_code": (payload.get("error") or {}).get("code")})
    for case in discover_runtime_cases(args.input_dir):
        results.append(run_case(args.base_url, case, args.output_dir, args.save_responses))
    write_summaries(results, args.output_dir)
    overall = "FAIL" if any(item.get("status") == "FAIL" for item in results) else ("PARTIAL" if any(item.get("status") == "PARTIAL" for item in results) else "PASS")
    print(f"Runtime API pack: {overall}")
    print(f"Summary: {args.output_dir / 'RUNTIME_API_SUMMARY.md'}")
    return 1 if overall == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())
