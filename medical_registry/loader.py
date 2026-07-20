import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping

from postprocessing.row_roles import cleanup_role_text, is_punctuation_or_noise


SUPPORTED_SCHEMA_VERSION = "1.0"
DEFAULT_REGISTRY_PATH = Path(__file__).resolve().with_name("tests.v1.json")
REQUIRED_TEST_FIELDS = {
    "test_code",
    "canonical_name",
    "category",
    "aliases",
    "compact_aliases",
    "expected_unit_families",
    "result_kind",
    "context_rules",
    "notes",
    "enabled",
}


class MedicalRegistryValidationError(ValueError):
    """Raised when the medical test registry is invalid."""


@dataclass(frozen=True)
class RegistryTest:
    test_code: str
    canonical_name: str
    category: str
    aliases: tuple[str, ...]
    compact_aliases: tuple[str, ...]
    expected_unit_families: tuple[str, ...]
    result_kind: str | None
    context_rules: Mapping[str, Any]
    notes: str
    enabled: bool
    kbs_test_id: str | None = None


@dataclass(frozen=True)
class RegistryAliasMatch:
    test: RegistryTest
    alias: str


@dataclass(frozen=True)
class MedicalRegistryIndexes:
    by_test_code: Mapping[str, RegistryTest]
    canonical_exact: Mapping[str, RegistryTest]
    alias_exact: Mapping[str, RegistryAliasMatch]
    normalized_alias_exact: Mapping[str, RegistryAliasMatch]
    compact_alias_exact: Mapping[str, RegistryAliasMatch]
    context_candidates: Mapping[str, tuple[RegistryTest, ...]]
    fuzzy_aliases: tuple[RegistryAliasMatch, ...]


@dataclass(frozen=True)
class MedicalRegistry:
    schema_version: str
    tests: tuple[RegistryTest, ...]
    indexes: MedicalRegistryIndexes

    @property
    def enabled_tests(self) -> tuple[RegistryTest, ...]:
        return tuple(test for test in self.tests if test.enabled)

    @property
    def alias_count(self) -> int:
        return len(self.indexes.alias_exact)

    @property
    def compact_alias_count(self) -> int:
        return len(self.indexes.compact_alias_exact)


def registry_name_key(text: str | None) -> str:
    key = cleanup_role_text(text)
    key = key.replace("#", " # ")
    key = key.replace("%", " % ")
    return re.sub(r"\s+", " ", key).strip()


def registry_compact_key(text: str | None) -> str:
    return re.sub(r"[^a-z0-9\u0600-\u06FF]+", "", registry_name_key(text))


def registry_exact_key(text: str | None) -> str:
    return re.sub(r"\s+", " ", str(text or "").strip().lower())


def load_medical_registry(path: str | Path = DEFAULT_REGISTRY_PATH) -> MedicalRegistry:
    registry_path = Path(path)
    try:
        data = json.loads(registry_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise MedicalRegistryValidationError(f"Medical registry file not found: {registry_path}") from exc
    except json.JSONDecodeError as exc:
        raise MedicalRegistryValidationError(f"Medical registry JSON is invalid: {exc}") from exc

    return build_medical_registry(data, source=str(registry_path))


@lru_cache(maxsize=1)
def get_default_registry() -> MedicalRegistry:
    return load_medical_registry(DEFAULT_REGISTRY_PATH)


def build_medical_registry(data: Mapping[str, Any], source: str = "<memory>") -> MedicalRegistry:
    schema_version = data.get("schema_version")
    if schema_version != SUPPORTED_SCHEMA_VERSION:
        raise MedicalRegistryValidationError(
            f"{source}: unsupported schema_version {schema_version!r}; expected {SUPPORTED_SCHEMA_VERSION!r}"
        )

    raw_tests = data.get("tests")
    if not isinstance(raw_tests, list):
        raise MedicalRegistryValidationError(f"{source}: tests must be a list")

    tests = tuple(_parse_test(raw, index, source) for index, raw in enumerate(raw_tests))
    _validate_unique_tests(tests, source)
    indexes = _build_indexes(tests, source)
    return MedicalRegistry(
        schema_version=schema_version,
        tests=tests,
        indexes=indexes,
    )


def _parse_test(raw: Any, index: int, source: str) -> RegistryTest:
    if not isinstance(raw, dict):
        raise MedicalRegistryValidationError(f"{source}: tests[{index}] must be an object")

    missing = sorted(REQUIRED_TEST_FIELDS - set(raw))
    if missing:
        raise MedicalRegistryValidationError(f"{source}: tests[{index}] missing required fields: {', '.join(missing)}")

    test_code = _required_str(raw, "test_code", index, source)
    canonical_name = _required_str(raw, "canonical_name", index, source)
    category = _required_str(raw, "category", index, source)
    aliases = _required_str_list(raw, "aliases", index, source)
    compact_aliases = _required_str_list(raw, "compact_aliases", index, source, allow_empty=True)
    unit_families = _required_str_list(raw, "expected_unit_families", index, source, allow_empty=True)
    result_kind = raw.get("result_kind")
    if result_kind is not None and not isinstance(result_kind, str):
        raise MedicalRegistryValidationError(f"{source}: tests[{index}].result_kind must be a string or null")
    context_rules = raw.get("context_rules")
    if not isinstance(context_rules, dict):
        raise MedicalRegistryValidationError(f"{source}: tests[{index}].context_rules must be an object")
    notes = raw.get("notes")
    if notes is None:
        notes = ""
    if not isinstance(notes, str):
        raise MedicalRegistryValidationError(f"{source}: tests[{index}].notes must be a string")
    enabled = raw.get("enabled")
    if not isinstance(enabled, bool):
        raise MedicalRegistryValidationError(f"{source}: tests[{index}].enabled must be boolean")
    kbs_test_id = raw.get("kbs_test_id")
    if kbs_test_id is not None and not isinstance(kbs_test_id, str):
        raise MedicalRegistryValidationError(f"{source}: tests[{index}].kbs_test_id must be a string or null")

    _validate_aliases(aliases, f"{source}: tests[{index}].aliases")
    _validate_aliases(compact_aliases, f"{source}: tests[{index}].compact_aliases")
    _validate_context_rules(context_rules, index, source)

    return RegistryTest(
        test_code=test_code,
        canonical_name=canonical_name,
        category=category,
        aliases=tuple(aliases),
        compact_aliases=tuple(compact_aliases),
        expected_unit_families=tuple(unit_families),
        result_kind=result_kind,
        context_rules=MappingProxyType(_freeze_context_rules(context_rules)),
        notes=notes,
        enabled=enabled,
        kbs_test_id=kbs_test_id,
    )


def _required_str(raw: Mapping[str, Any], field: str, index: int, source: str) -> str:
    value = raw.get(field)
    if not isinstance(value, str) or not value.strip():
        raise MedicalRegistryValidationError(f"{source}: tests[{index}].{field} must be a non-empty string")
    return value.strip()


def _required_str_list(
    raw: Mapping[str, Any],
    field: str,
    index: int,
    source: str,
    *,
    allow_empty: bool = False,
) -> list[str]:
    value = raw.get(field)
    if not isinstance(value, list):
        raise MedicalRegistryValidationError(f"{source}: tests[{index}].{field} must be a list")
    if not allow_empty and not value:
        raise MedicalRegistryValidationError(f"{source}: tests[{index}].{field} must not be empty")
    result = []
    for item_index, item in enumerate(value):
        if not isinstance(item, str):
            raise MedicalRegistryValidationError(
                f"{source}: tests[{index}].{field}[{item_index}] must be a string"
            )
        result.append(item)
    return result


def _validate_aliases(aliases: list[str], location: str) -> None:
    for alias in aliases:
        if not alias.strip():
            raise MedicalRegistryValidationError(f"{location}: empty alias is not allowed")
        if is_punctuation_or_noise(alias):
            raise MedicalRegistryValidationError(f"{location}: punctuation-only alias is not allowed: {alias!r}")
        if not registry_name_key(alias):
            raise MedicalRegistryValidationError(f"{location}: alias normalizes to an empty key: {alias!r}")


def _validate_context_rules(context_rules: Mapping[str, Any], index: int, source: str) -> None:
    for field in ("base_aliases", "required_markers", "forbidden_markers", "allowed_unit_families"):
        value = context_rules.get(field, [])
        if not isinstance(value, list):
            raise MedicalRegistryValidationError(f"{source}: tests[{index}].context_rules.{field} must be a list")
        for item_index, item in enumerate(value):
            if not isinstance(item, str) or not item.strip():
                raise MedicalRegistryValidationError(
                    f"{source}: tests[{index}].context_rules.{field}[{item_index}] must be a non-empty string"
                )


def _freeze_context_rules(context_rules: Mapping[str, Any]) -> dict[str, Any]:
    return {
        key: tuple(value) if isinstance(value, list) else value
        for key, value in context_rules.items()
    }


def _validate_unique_tests(tests: tuple[RegistryTest, ...], source: str) -> None:
    by_code: dict[str, RegistryTest] = {}
    by_canonical: dict[str, RegistryTest] = {}

    for test in tests:
        existing_code = by_code.get(test.test_code)
        if existing_code is not None:
            raise MedicalRegistryValidationError(f"{source}: duplicate test_code {test.test_code!r}")
        by_code[test.test_code] = test

        if not test.enabled:
            continue

        canonical_key = registry_name_key(test.canonical_name)
        existing_canonical = by_canonical.get(canonical_key)
        if existing_canonical is not None:
            raise MedicalRegistryValidationError(
                f"{source}: duplicate canonical name {test.canonical_name!r} for "
                f"{existing_canonical.test_code} and {test.test_code}"
            )
        by_canonical[canonical_key] = test


def _build_indexes(tests: tuple[RegistryTest, ...], source: str) -> MedicalRegistryIndexes:
    by_test_code = {test.test_code: test for test in tests}
    canonical_exact: dict[str, RegistryTest] = {}
    alias_exact: dict[str, RegistryAliasMatch] = {}
    normalized_alias_exact: dict[str, RegistryAliasMatch] = {}
    compact_alias_exact: dict[str, RegistryAliasMatch] = {}
    context_candidates: dict[str, list[RegistryTest]] = {}
    fuzzy_aliases: list[RegistryAliasMatch] = []

    for test in tests:
        if not test.enabled:
            continue

        canonical_exact[registry_name_key(test.canonical_name)] = test
        _add_alias(alias_exact, registry_exact_key(test.canonical_name), test, test.canonical_name, source, "exact canonical")
        _add_alias(normalized_alias_exact, registry_name_key(test.canonical_name), test, test.canonical_name, source, "normalized canonical")
        _add_alias(compact_alias_exact, registry_compact_key(test.canonical_name), test, test.canonical_name, source, "compact canonical")
        fuzzy_aliases.append(RegistryAliasMatch(test=test, alias=test.canonical_name))

        for alias in test.aliases:
            _add_alias(alias_exact, registry_exact_key(alias), test, alias, source, "exact alias")
            _add_alias(normalized_alias_exact, registry_name_key(alias), test, alias, source, "normalized alias")
            compact_key = registry_compact_key(alias)
            if compact_key and _markers_compatible(registry_name_key(alias), registry_name_key(alias)):
                _add_alias(compact_alias_exact, compact_key, test, alias, source, "compact alias")
            fuzzy_aliases.append(RegistryAliasMatch(test=test, alias=alias))

        for alias in test.compact_aliases:
            _add_alias(compact_alias_exact, registry_compact_key(alias), test, alias, source, "explicit compact alias")
            fuzzy_aliases.append(RegistryAliasMatch(test=test, alias=alias))

        for base_alias in test.context_rules.get("base_aliases", ()):
            key = registry_name_key(base_alias)
            context_candidates.setdefault(key, []).append(test)
            fuzzy_aliases.append(RegistryAliasMatch(test=test, alias=base_alias))

    return MedicalRegistryIndexes(
        by_test_code=MappingProxyType(by_test_code),
        canonical_exact=MappingProxyType(canonical_exact),
        alias_exact=MappingProxyType(alias_exact),
        normalized_alias_exact=MappingProxyType(normalized_alias_exact),
        compact_alias_exact=MappingProxyType(compact_alias_exact),
        context_candidates=MappingProxyType({key: tuple(value) for key, value in context_candidates.items()}),
        fuzzy_aliases=tuple(fuzzy_aliases),
    )


def _add_alias(
    index: dict[str, RegistryAliasMatch],
    key: str,
    test: RegistryTest,
    alias: str,
    source: str,
    index_name: str,
) -> None:
    if not key:
        raise MedicalRegistryValidationError(f"{source}: empty {index_name} key for alias {alias!r}")

    existing = index.get(key)
    if existing is None:
        index[key] = RegistryAliasMatch(test=test, alias=alias)
        return

    if existing.test.test_code == test.test_code:
        return

    if _context_can_disambiguate(existing.test, test):
        index.pop(key)
        return

    raise MedicalRegistryValidationError(
        f"{source}: duplicate {index_name} {alias!r} maps to both "
        f"{existing.test.test_code} and {test.test_code}"
    )


def _context_can_disambiguate(first: RegistryTest, second: RegistryTest) -> bool:
    return _has_context_disambiguation(first) and _has_context_disambiguation(second)


def _has_context_disambiguation(test: RegistryTest) -> bool:
    rules = test.context_rules
    return bool(rules.get("required_markers") or rules.get("allowed_unit_families") or rules.get("required_section_roles"))


def _markers_compatible(source_key: str, alias_key: str) -> bool:
    for marker in ("#", "%"):
        if marker in alias_key and marker not in source_key:
            return False
        if marker in source_key and marker not in alias_key:
            return False
    return True
