from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from api.errors import APIError


REPO_ROOT = Path(__file__).resolve().parents[1]
PROFILE_DIR = REPO_ROOT / "config" / "api_response_profiles"
SUPPORTED_CONTRACT_VERSIONS = {"1.0", "2.0"}
DEFAULT_PROFILE_NAME = "report"
BUILTIN_PROFILE_NAMES = ("report", "full", "compact", "integration")
REPORT_CONTRACT_PROFILE_NAMES = {"report", "compact", "integration"}
REPORT_TEST_FIELDS = (
    "order",
    "row_id",
    "page",
    "test_code",
    "name",
    "original_name",
    "value",
    "value_raw",
    "unit",
    "reference_range",
    "flag",
    "needs_review",
    "review_reasons",
)
ALLOWED_TOP_LEVEL_SECTIONS = {"document", "quality", "pages", "tests", "review_queue", "warnings", "diagnostics"}
TOP_LEVEL_SECTION_ORDER = ("document", "quality", "pages", "tests", "review_queue", "warnings", "diagnostics")
ALLOWED_TEST_FIELDS = {
    "row_id",
    "page_number",
    "source_type",
    "original_test_name",
    "canonical_name",
    "test_code",
    "kbs_test_id",
    "value",
    "unit",
    "reference_range",
    "flag",
    "confidence",
    "quality",
    "review_status",
    "warnings",
    "review_reasons",
}
ALLOWED_PAGE_FIELDS = {"page_number", "status", "classification", "source_type", "quality", "tests", "warnings", "error", "errors", "row_count"}
PROFILE_KEYS = {
    "profile",
    "include",
    "test_fields",
    "page_fields",
    "field_aliases",
    "include_internal_provenance",
    "omit_null_fields",
    "omit_empty_lists",
    "omit_empty_objects",
    "flatten_single_page",
}
PROFILE_META_KEYS = {"name", "version", "description", "response_contract_version", "default"}
SAFE_ALIAS_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]{0,63}$")


@dataclass(frozen=True)
class ResponseProfile:
    name: str
    version: str
    description: str
    response_contract_version: str
    default: bool
    include: dict[str, bool]
    test_fields: tuple[str, ...]
    page_fields: tuple[str, ...]
    field_aliases: dict[str, str]
    include_internal_provenance: bool
    omit_null_fields: bool
    omit_empty_lists: bool
    omit_empty_objects: bool
    flatten_single_page: bool

    def metadata(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "response_contract_version": self.response_contract_version,
            "default": self.default,
        }

    def public_summary(self) -> dict[str, Any]:
        if self.name in REPORT_CONTRACT_PROFILE_NAMES:
            return {
                **self.metadata(),
                "response_shape": "ordered_report",
                "top_level_field": "report",
                "test_fields": list(REPORT_TEST_FIELDS),
                "omits_debug_internals": True,
            }
        return {
            **self.metadata(),
            "response_shape": "canonical_debug",
            "top_level_field": "data",
            "include": dict(self.include),
            "test_fields": list(self.test_fields),
            "page_fields": list(self.page_fields),
            "field_aliases": dict(self.field_aliases),
            "omit_null_fields": self.omit_null_fields,
            "omit_empty_lists": self.omit_empty_lists,
            "omit_empty_objects": self.omit_empty_objects,
            "flatten_single_page": self.flatten_single_page,
        }


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _reject_unknown_keys(data: dict[str, Any], allowed: set[str], label: str) -> None:
    unknown = sorted(set(data) - allowed)
    if unknown:
        raise ValueError(f"{label} contains unknown key(s): {', '.join(unknown)}")


def _validate_aliases(aliases: dict[str, Any], included_fields: tuple[str, ...]) -> dict[str, str]:
    if not isinstance(aliases, dict):
        raise ValueError("field_aliases must be an object.")
    result: dict[str, str] = {}
    alias_values = []
    included = set(included_fields)
    for source, alias in aliases.items():
        if source not in ALLOWED_TEST_FIELDS:
            raise ValueError(f"Unknown alias source field: {source}")
        if source not in included:
            raise ValueError(f"Alias source field is not included in test_fields: {source}")
        if not isinstance(alias, str) or not SAFE_ALIAS_PATTERN.fullmatch(alias):
            raise ValueError(f"Unsafe alias for {source}: {alias!r}")
        if alias in included and alias != source:
            raise ValueError(f"Alias collision for {source}: {alias}")
        result[source] = alias
        alias_values.append(alias)
    if len(alias_values) != len(set(alias_values)):
        raise ValueError("Duplicate aliases are not allowed.")
    final_keys = [result.get(field, field) for field in included_fields]
    if len(final_keys) != len(set(final_keys)):
        raise ValueError("Alias mapping collides with included output fields.")
    return result


def validate_profile(data: dict[str, Any], expected_name: str | None = None) -> ResponseProfile:
    _reject_unknown_keys(data, PROFILE_KEYS, "profile")
    meta = data.get("profile")
    if not isinstance(meta, dict):
        raise ValueError("profile metadata must be an object.")
    _reject_unknown_keys(meta, PROFILE_META_KEYS, "profile metadata")
    name = meta.get("name")
    if expected_name is not None and name != expected_name:
        raise ValueError(f"Profile file name {expected_name} does not match profile name {name}.")
    if name not in BUILTIN_PROFILE_NAMES:
        raise ValueError(f"Unsupported profile name: {name}")
    version = str(meta.get("version") or "")
    if version != "1.0":
        raise ValueError(f"Unsupported profile version for {name}: {version}")
    contract = str(meta.get("response_contract_version") or "")
    if contract not in SUPPORTED_CONTRACT_VERSIONS:
        raise ValueError(f"Unsupported response contract version for {name}: {contract}")
    include = data.get("include")
    if not isinstance(include, dict):
        raise ValueError("include must be an object.")
    _reject_unknown_keys(include, ALLOWED_TOP_LEVEL_SECTIONS, "include")
    normalized_include = {key: bool(include.get(key, False)) for key in TOP_LEVEL_SECTION_ORDER}
    test_fields = tuple(data.get("test_fields") or ())
    unknown_test = sorted(set(test_fields) - ALLOWED_TEST_FIELDS)
    if unknown_test:
        raise ValueError(f"Unknown test field(s): {', '.join(unknown_test)}")
    if len(test_fields) != len(set(test_fields)):
        raise ValueError("Duplicate test_fields are not allowed.")
    page_fields = tuple(data.get("page_fields") or ())
    unknown_page = sorted(set(page_fields) - ALLOWED_PAGE_FIELDS)
    if unknown_page:
        raise ValueError(f"Unknown page field(s): {', '.join(unknown_page)}")
    if len(page_fields) != len(set(page_fields)):
        raise ValueError("Duplicate page_fields are not allowed.")
    aliases = _validate_aliases(data.get("field_aliases") or {}, test_fields)
    return ResponseProfile(
        name=str(name),
        version=version,
        description=str(meta.get("description") or ""),
        response_contract_version=contract,
        default=bool(meta.get("default", False)),
        include=normalized_include,
        test_fields=test_fields,
        page_fields=page_fields,
        field_aliases=aliases,
        include_internal_provenance=bool(data.get("include_internal_provenance", False)),
        omit_null_fields=bool(data.get("omit_null_fields", False)),
        omit_empty_lists=bool(data.get("omit_empty_lists", False)),
        omit_empty_objects=bool(data.get("omit_empty_objects", False)),
        flatten_single_page=bool(data.get("flatten_single_page", False)),
    )


@lru_cache(maxsize=1)
def load_profiles() -> dict[str, ResponseProfile]:
    profiles = {}
    for name in BUILTIN_PROFILE_NAMES:
        path = PROFILE_DIR / f"{name}.json"
        profiles[name] = validate_profile(_load_json(path), expected_name=name)
    defaults = [profile.name for profile in profiles.values() if profile.default]
    if defaults != [DEFAULT_PROFILE_NAME]:
        raise ValueError("Exactly one default profile named 'report' is required.")
    return profiles


def reload_profiles_for_tests() -> dict[str, ResponseProfile]:
    load_profiles.cache_clear()
    return load_profiles()


def get_profile(name: str | None = None) -> ResponseProfile:
    requested = name or DEFAULT_PROFILE_NAME
    profiles = load_profiles()
    if requested not in profiles:
        raise APIError(
            "response_profile_not_found",
            "The requested response profile does not exist.",
            {"profile": requested},
            status_code=400,
        )
    return profiles[requested]


def list_profile_metadata() -> list[dict[str, Any]]:
    return [load_profiles()[name].metadata() for name in BUILTIN_PROFILE_NAMES]


def profile_status() -> dict[str, Any]:
    profiles = load_profiles()
    return {"status": "ok", "count": len(profiles), "default": DEFAULT_PROFILE_NAME}
