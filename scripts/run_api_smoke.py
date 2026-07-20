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


DEFAULT_BASE_URL = "http://127.0.0.1:8000"


def http_json(method: str, base_url: str, path: str, *, headers: dict[str, str] | None = None, data: bytes | None = None, content_type: str | None = None) -> tuple[int, dict]:
    request_headers = dict(headers or {})
    if content_type:
        request_headers["Content-Type"] = content_type
    request = Request(urljoin(base_url.rstrip("/") + "/", path.lstrip("/")), data=data, method=method, headers=request_headers)
    try:
        with urlopen(request, timeout=120) as response:
            body = response.read().decode("utf-8")
            return response.status, json.loads(body) if body else {}
    except HTTPError as exc:
        body = exc.read().decode("utf-8")
        return exc.code, json.loads(body) if body else {}
    except URLError as exc:
        return 0, {"error": {"code": "connection_failed", "message": str(exc.reason)}}


def multipart_body(fields: dict[str, str], file_path: Path) -> tuple[bytes, str]:
    boundary = f"----ocr-smoke-{uuid.uuid4().hex}"
    content_type = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
    parts: list[bytes] = []
    for name, value in fields.items():
        parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{value}\r\n".encode("utf-8"))
    parts.append(
        (
            f"--{boundary}\r\n"
            f"Content-Disposition: form-data; name=\"file\"; filename=\"{file_path.name}\"\r\n"
            f"Content-Type: {content_type}\r\n\r\n"
        ).encode("utf-8")
        + file_path.read_bytes()
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def summarize_analyze(status_code: int, payload: dict) -> dict:
    report = payload.get("report") or {}
    return {
        "http_status": status_code,
        "api_success": payload.get("success"),
        "request_id": payload.get("request_id"),
        "profile": (payload.get("response_profile") or {}).get("name"),
        "document_status": report.get("status"),
        "document_type": report.get("document_type"),
        "page_count": report.get("pages_count"),
        "row_count": report.get("tests_count"),
        "review_required": report.get("needs_review"),
        "error_code": (payload.get("error") or {}).get("code"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a small smoke check against a running OCR API.")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--profile", choices=("report", "full", "compact", "integration"), default="report")
    parser.add_argument("--file", type=Path)
    args = parser.parse_args()

    checks = []
    for path in ("/health", "/api/v1/health/ready", "/api/v1/info", "/api/v1/response-profiles"):
        request_id = f"smoke-{uuid.uuid4().hex[:12]}"
        status_code, payload = http_json("GET", args.base_url, path, headers={"X-Request-ID": request_id})
        ok = status_code == 200 and payload
        checks.append({"name": path, "status": "PASS" if ok else "FAIL", "http_status": status_code, "request_id": payload.get("request_id") or request_id})

    if args.file:
        body, content_type = multipart_body({"response_profile": args.profile}, args.file)
        request_id = f"smoke-{uuid.uuid4().hex[:12]}"
        status_code, payload = http_json("POST", args.base_url, "/api/v1/ocr/analyze", headers={"X-Request-ID": request_id}, data=body, content_type=content_type)
        summary = summarize_analyze(status_code, payload)
        ok = status_code == 200 and payload.get("success") is True and summary["request_id"] == request_id
        checks.append({"name": "/api/v1/ocr/analyze", "status": "PASS" if ok else "FAIL", **summary})
    else:
        checks.append({"name": "/api/v1/ocr/analyze", "status": "PARTIAL", "note": "skipped; pass --file to exercise OCR"})

    overall = "FAIL" if any(item["status"] == "FAIL" for item in checks) else ("PARTIAL" if any(item["status"] == "PARTIAL" for item in checks) else "PASS")
    print(f"API smoke: {overall}")
    for item in checks:
        print(json.dumps(item, ensure_ascii=False, sort_keys=True))
    return 1 if overall == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())
