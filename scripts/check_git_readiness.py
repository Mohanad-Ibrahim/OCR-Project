from __future__ import annotations

import argparse
import re
import subprocess
import sys
from dataclasses import dataclass, field
from fnmatch import fnmatch
from pathlib import Path


IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp", ".gif"}
PYTHON_CACHE_NAMES = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".pyre", ".pytype"}
ENVIRONMENT_NAMES = {".venv", "venv", "env", "ENV", ".conda", "conda-env"}
RUNTIME_OUTPUT_PARTS = {
    "generated_outputs",
    "generated_results",
    "manual_baseline_output",
    "manual_cli_output",
    "manual_cli_pdf_output",
    "pdf_pages",
    "page_artifacts",
    "preprocessing_outputs",
    "preprocessing_steps",
    "working_images",
    "debug_images",
    "diagnostics_images",
    "uploaded_files",
    "uploads",
    "request_workspaces",
    "table_row_building_output1",
}
RUNTIME_OUTPUT_DIRS = {
    "generated_lab_dataset",
    "generated_lab_dataset_small",
    "generated_lab_dataset_sample",
    "runtime_pdf_test_pack/generated_inputs",
    "runtime_pdf_test_pack/generated_outputs",
    "runtime_api_test_pack/generated_results",
    "runtime_api_test_pack/generated_outputs",
}
MODEL_CACHE_NAMES = {".paddlex", "paddle_models", "models_cache", "model_cache"}
GENERATED_EXPORT_NAMES = {
    "table_rows_result.json",
    "table_rows_result.html",
    "ocr_tokens.json",
    "RUNTIME_SUMMARY.md",
    "runtime_summary.json",
    "RUNTIME_API_SUMMARY.md",
    "runtime_api_summary.json",
}
REQUIRED_PATHS = (
    "README.md",
    "requirements.txt",
    ".env.example",
    "api/app.py",
    "pipeline.py",
    "artifacts/openapi.json",
    "config/api_response_profiles",
    "medical_registry/tests.v1.json",
    "scripts/validate_medical_registry.py",
    "runtime_pdf_test_pack/generate_pdf_test_pack.py",
    "runtime_api_test_pack/run_api_runtime_pack.py",
)
LARGE_FILE_BYTES = 5 * 1024 * 1024
SKIP_DIRS = {".git"}
DOC_EXTENSIONS = {".md", ".rst"}
LINK_RE = re.compile(r"!?\[[^\]]*]\(([^)]+)\)")


@dataclass
class ReadinessReport:
    root: Path
    required_missing: list[str] = field(default_factory=list)
    images: list[str] = field(default_factory=list)
    generated_outputs: list[str] = field(default_factory=list)
    python_caches: list[str] = field(default_factory=list)
    environments: list[str] = field(default_factory=list)
    env_files: list[str] = field(default_factory=list)
    model_caches: list[str] = field(default_factory=list)
    large_files: list[str] = field(default_factory=list)
    broken_doc_links: list[str] = field(default_factory=list)
    tracked_images: list[str] = field(default_factory=list)
    tracked_deleted_images: list[str] = field(default_factory=list)

    @property
    def errors(self) -> list[str]:
        return (
            self.required_missing
            + self.images
            + self.generated_outputs
            + self.python_caches
            + self.environments
            + self.env_files
            + self.model_caches
            + self.large_files
            + self.broken_doc_links
            + self.tracked_images
        )


def repo_root_from_script() -> Path:
    return Path(__file__).resolve().parents[1]


def rel_path(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def iter_paths(root: Path):
    for path in root.rglob("*"):
        try:
            relative_parts = path.relative_to(root).parts
        except ValueError:
            continue
        if any(part in SKIP_DIRS for part in relative_parts):
            continue
        yield path


def path_matches_dir(relative: str, dirname: str) -> bool:
    normalized = relative.rstrip("/")
    return normalized == dirname or normalized.startswith(f"{dirname}/")


def is_runtime_output(relative: str, path: Path) -> bool:
    if path.name in GENERATED_EXPORT_NAMES:
        return True
    if any(path_matches_dir(relative, item) for item in RUNTIME_OUTPUT_DIRS):
        return True
    parts = set(Path(relative).parts)
    return bool(parts & RUNTIME_OUTPUT_PARTS)


def is_git_ignored_by_rules(relative: str, patterns: list[str]) -> bool:
    ignored = False
    for pattern in patterns:
        pattern = pattern.strip()
        if not pattern or pattern.startswith("#"):
            continue
        negate = pattern.startswith("!")
        if negate:
            pattern = pattern[1:]
        pattern = pattern.rstrip("/")
        if pattern.endswith("/**"):
            pattern = pattern[:-3]
        candidates = {relative, Path(relative).name}
        matched = any(fnmatch(candidate, pattern) for candidate in candidates)
        if "/" in pattern:
            matched = matched or fnmatch(relative, pattern) or relative.startswith(f"{pattern}/")
        if matched:
            ignored = not negate
    return ignored


def load_gitignore_patterns(root: Path) -> list[str]:
    gitignore = root / ".gitignore"
    if not gitignore.exists():
        return []
    return gitignore.read_text(encoding="utf-8").splitlines()


def find_broken_doc_links(root: Path) -> list[str]:
    broken: list[str] = []
    for doc in iter_paths(root):
        if not doc.is_file() or doc.suffix.lower() not in DOC_EXTENSIONS:
            continue
        text = doc.read_text(encoding="utf-8", errors="ignore")
        for match in LINK_RE.finditer(text):
            target = match.group(1).split("#", 1)[0].strip()
            if not target or target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            if target.startswith("<") and target.endswith(">"):
                target = target[1:-1]
            if re.match(r"^[A-Za-z]:", target):
                continue
            target_path = (doc.parent / target).resolve()
            try:
                target_path.relative_to(root)
            except ValueError:
                continue
            if not target_path.exists():
                broken.append(f"{rel_path(doc, root)} -> {target}")
    return sorted(set(broken))


def tracked_image_status(root: Path) -> tuple[list[str], list[str]]:
    git_dir = root / ".git"
    if not git_dir.exists():
        return [], []
    try:
        result = subprocess.run(
            ["git", "ls-files"],
            cwd=root,
            text=True,
            capture_output=True,
            check=False,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return [], []
    if result.returncode != 0:
        return [], []
    present = []
    deleted = []
    for line in result.stdout.splitlines():
        if Path(line).suffix.lower() not in IMAGE_EXTENSIONS:
            continue
        if (root / line).exists():
            present.append(line)
        else:
            deleted.append(line)
    return sorted(present), sorted(deleted)


def scan_repository(root: Path, *, large_file_bytes: int = LARGE_FILE_BYTES) -> ReadinessReport:
    root = root.resolve()
    report = ReadinessReport(root=root)

    for required in REQUIRED_PATHS:
        if not (root / required).exists():
            report.required_missing.append(required)

    for path in iter_paths(root):
        relative = rel_path(path, root)
        name = path.name
        suffix = path.suffix.lower()
        parts = set(path.relative_to(root).parts)

        if path.is_file() and suffix in IMAGE_EXTENSIONS:
            report.images.append(relative)
        if is_runtime_output(relative, path):
            report.generated_outputs.append(relative)
        if path.is_dir() and name in PYTHON_CACHE_NAMES:
            report.python_caches.append(relative)
        if path.is_file() and suffix in {".pyc", ".pyo"}:
            report.python_caches.append(relative)
        if path.is_dir() and (name in ENVIRONMENT_NAMES or name.startswith("env")):
            report.environments.append(relative)
        if path.is_file() and name.startswith(".env") and name != ".env.example":
            report.env_files.append(relative)
        if path.is_dir() and (name in MODEL_CACHE_NAMES or bool(parts & MODEL_CACHE_NAMES)):
            report.model_caches.append(relative)
        if path.is_file() and path.stat().st_size > large_file_bytes:
            report.large_files.append(f"{relative} ({path.stat().st_size} bytes)")

    report.broken_doc_links = find_broken_doc_links(root)
    report.tracked_images, report.tracked_deleted_images = tracked_image_status(root)

    for field_name in (
        "images",
        "generated_outputs",
        "python_caches",
        "environments",
        "env_files",
        "model_caches",
        "large_files",
        "required_missing",
    ):
        setattr(report, field_name, sorted(set(getattr(report, field_name))))
    return report


def print_section(title: str, items: list[str], *, ok_text: str = "OK") -> None:
    print(f"\n{title}")
    if not items:
        print(f"  {ok_text}")
        return
    for item in items:
        print(f"  - {item}")


def print_report(report: ReadinessReport) -> None:
    print(f"Git readiness scan root: {report.root}")
    print_section("Required files", report.required_missing)
    print_section("Images", report.images)
    print_section("Generated outputs", report.generated_outputs)
    print_section("Python caches", report.python_caches)
    print_section("Environments", report.environments)
    print_section("Secrets/environment files", report.env_files)
    print_section("Model caches", report.model_caches)
    print_section("Large files", report.large_files)
    print_section("Broken documentation links", report.broken_doc_links)
    print_section("Tracked images", report.tracked_images)
    print_section("Tracked deleted images requiring manual Git review", report.tracked_deleted_images)
    print("\nFinal status")
    if report.errors:
        print("  FAIL: repository contains forbidden or missing GitHub-readiness items.")
    else:
        print("  PASS: repository is ready for GitHub artifact policy.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check repository readiness for GitHub cleanup policy.")
    parser.add_argument("--root", type=Path, default=repo_root_from_script(), help="Repository root to scan.")
    parser.add_argument("--large-file-bytes", type=int, default=LARGE_FILE_BYTES, help="Large-file warning threshold.")
    args = parser.parse_args(argv)

    report = scan_repository(args.root, large_file_bytes=args.large_file_bytes)
    print_report(report)
    return 1 if report.errors else 0


if __name__ == "__main__":
    sys.exit(main())
