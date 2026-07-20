from pathlib import Path
import sys


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from medical_registry.loader import DEFAULT_REGISTRY_PATH, MedicalRegistryValidationError, load_medical_registry


def main() -> int:
    try:
        registry = load_medical_registry(DEFAULT_REGISTRY_PATH)
    except MedicalRegistryValidationError as exc:
        print(f"Medical registry validation failed: {exc}", file=sys.stderr)
        return 1

    print(f"schema_version: {registry.schema_version}")
    print(f"enabled_test_count: {len(registry.enabled_tests)}")
    print(f"alias_count: {registry.alias_count}")
    print(f"compact_alias_count: {registry.compact_alias_count}")
    print("conflicts: none")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
