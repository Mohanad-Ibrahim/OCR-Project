from __future__ import annotations

import importlib.util
import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

ENV311_SITE_PACKAGES = Path.home() / ".conda" / "envs" / "env311" / "Lib" / "site-packages"
if importlib.util.find_spec("fastapi") is None and ENV311_SITE_PACKAGES.exists():
    sys.path.insert(0, str(ENV311_SITE_PACKAGES))


REQUIRED_ROUTES = {
    "/health",
    "/api/v1/health/ready",
    "/api/v1/info",
    "/api/v1/ocr/analyze",
    "/api/v1/response-profiles",
    "/api/v1/response-profiles/{profile_name}",
}

REQUIRED_ENV_KEYS = {
    "API_HOST",
    "API_PORT",
    "API_MAX_UPLOAD_BYTES",
    "API_MAX_PDF_PAGES",
    "API_REQUEST_TIMEOUT_SECONDS",
    "API_MAX_CONCURRENT_OCR_REQUESTS",
    "API_MAX_IMAGE_PIXELS",
    "API_CORS_ORIGINS",
}


def check_api_runtime() -> tuple[str, list[str]]:
    failures: list[str] = []
    from api.app import app
    from api.response_profiles import DEFAULT_PROFILE_NAME, load_profiles
    from ocr.model_provider import model_provider_diagnostics

    schema = app.openapi()
    route_paths = {getattr(route, "path", "") for route in app.routes}
    missing_routes = sorted(REQUIRED_ROUTES - route_paths)
    if missing_routes:
        failures.append(f"missing routes: {', '.join(missing_routes)}")
    if DEFAULT_PROFILE_NAME != "report":
        failures.append("default response profile is not report")
    if sorted(load_profiles()) != ["compact", "full", "integration", "report"]:
        failures.append("response profiles did not load deterministically")
    if model_provider_diagnostics()["cached_models"]:
        failures.append("PaddleOCR engine initialized during import")
    if "/api/v1/ocr/analyze" not in schema.get("paths", {}):
        failures.append("OpenAPI schema does not include analyze route")
    env_text = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    missing_env = sorted(key for key in REQUIRED_ENV_KEYS if key not in env_text)
    if missing_env:
        failures.append(f".env.example missing keys: {', '.join(missing_env)}")
    return ("FAIL" if failures else "PASS"), failures


def main() -> int:
    status, failures = check_api_runtime()
    print(f"API runtime check: {status}")
    for failure in failures:
        print(f"- {failure}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
