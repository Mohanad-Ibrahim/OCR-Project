from __future__ import annotations

import json
import importlib.util
import sys
import argparse
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
ENV311_SITE_PACKAGES = Path.home() / ".conda" / "envs" / "env311" / "Lib" / "site-packages"
if importlib.util.find_spec("fastapi") is None and ENV311_SITE_PACKAGES.exists():
    sys.path.insert(0, str(ENV311_SITE_PACKAGES))

from api.app import app


def render_openapi() -> str:
    schema = app.openapi()
    return json.dumps(schema, ensure_ascii=False, indent=2, sort_keys=True)


def export_openapi(output_path: str | Path = "artifacts/openapi.json") -> Path:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_openapi(), encoding="utf-8")
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description="Export or verify the deterministic OpenAPI artifact.")
    parser.add_argument("--output", default="artifacts/openapi.json", help="OpenAPI artifact path.")
    parser.add_argument("--check", action="store_true", help="Fail if the OpenAPI artifact is stale.")
    args = parser.parse_args()
    path = Path(args.output)
    if args.check:
        current = render_openapi()
        existing = path.read_text(encoding="utf-8") if path.exists() else ""
        if existing != current:
            print(f"OpenAPI schema is stale: {path}")
            return 1
        print(f"OpenAPI schema is current: {path}")
        return 0
    exported = export_openapi(path)
    print(f"OpenAPI schema exported to: {exported}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
