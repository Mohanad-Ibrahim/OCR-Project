# OCR-003.1 Implementation Report

## Status

PASS

## Current Normalization Architecture Found

- `postprocessing/normalizers.py` contained OCR-003 hardcoded exact aliases and differential context mappings.
- `postprocessing/dictionaries.py` still contains legacy generated medical dictionaries and unit dictionaries. OCR-003.1 keeps unit dictionaries unchanged, but medical test-name normalization now uses the registry instead of scanning `LAB_TEST_DICTIONARY`.
- `postprocessing/row_postprocessor.py` applies row-role classification before normalization and filters rejected rows from returned medical results.
- `postprocessing/row_roles.py` contains non-result row detection for section headings, comments, narrative/footer text, empty names, and punctuation-only noise.
- `adapters/kbs_adapter.py` maps OCR rows to KBS IDs using its own KBS-provided aliases and cleaned canonical names.
- OCR-003 tests covered safe exact matching, percentage/absolute disambiguation, non-result rejection, low-confidence fuzzy blocking, and baseline fixture regressions.

## Registry Architecture Implemented

- Added versioned registry data at `medical_registry/tests.v1.json`.
- Added validated loader and immutable indexed registry structures in `medical_registry/loader.py`.
- Added `scripts/validate_medical_registry.py` for deterministic validation without PaddleOCR.
- Refactored medical test-name normalization to resolve through registry indexes.
- Added `test_code` to normalization metadata while preserving existing metadata fields.

Schema version:

```text
1.0
```

Registered enabled tests:

```text
33
```

Indexed exact aliases:

```text
182
```

Indexed compact aliases:

```text
164
```

## Resolution Order

The normalizer now applies:

1. Exact canonical-name match.
2. Exact alias match.
3. Normalized exact alias match.
4. Compact exact alias match.
5. Context-aware exact candidate selection.
6. Conservative fuzzy matching across registry aliases only.
7. Raw-value preservation as unresolved.

Exact registry matches always beat fuzzy matching. Fuzzy matching remains conservative and is blocked for low-confidence unsafe candidates.

## Conflicts Detected And Resolved

- `ALBUMIN` is registered only for `Albumin`, not `Albumin/Globulin Ratio`.
- `INORGANIC PHOSPHORUS` is registered for `Inorganic Phosphorus`, not the legacy broader phosphorus display name.
- `HB`, `CELL COUNT`, and standalone `PROTEIN` were intentionally not added as aliases because they are ambiguous.
- Full-name differential forms with `#`, such as `Neutrophils #`, are resolved through context rules to preserve percentage/absolute distinction.
- No registry validation conflicts remain.

## Files Created

- `medical_registry/__init__.py`
- `medical_registry/loader.py`
- `medical_registry/tests.v1.json`
- `scripts/validate_medical_registry.py`
- `tests/unit/test_medical_registry.py`
- `docs/MEDICAL_TEST_REGISTRY_GUIDE.md`
- `docs/OCR_003_1_MANUAL_RUN_GUIDE.md`
- `docs/OCR_003_1_IMPLEMENTATION_REPORT.md`

## Files Modified

- `postprocessing/normalizers.py`

## Tests Added

- Registry validation tests for valid data, duplicate `test_code`, duplicate canonical name, duplicate alias conflict, empty alias, punctuation-only alias, missing required field, and unsupported schema version.
- Registry alias tests for `TOTAL ERYTHROCYTE (RBC) COUNT`, `RBCCOUNT`, `TOTAL WBC COUNT`, `WBCCOUNT`, `RDW(RED CELL DISTRIBUTION`, `ALBUMIN`, `A/G RATIO`, `INORGANIC PHOSPHORUS`, `HAEMOTOCRIT`, and `MCHC(MEAN CELL HB`.
- Extensibility test showing CRP can resolve through a temporary registry entry without Python normalization changes.
- Baseline fixture regressions for `cbc_01` and `cbc_03`.

## Test Results

Static validation:

```powershell
python -m py_compile medical_registry\loader.py scripts\validate_medical_registry.py postprocessing\normalizers.py postprocessing\row_postprocessor.py postprocessing\row_roles.py
```

Result: PASS

Registry validation CLI:

```powershell
python scripts\validate_medical_registry.py
```

Result: PASS

Output:

```text
schema_version: 1.0
enabled_test_count: 33
alias_count: 182
compact_alias_count: 164
conflicts: none
```

Deterministic unit tests:

```powershell
python -m pytest tests\unit
```

Result: PASS, 75 passed

Runtime OCR was not executed.

## KBS Compatibility Notes

The KBS adapter was inspected and not modified. It currently maps OCR rows using KBS-provided names, short names, aliases, and canonical display text.

OCR-003.1 preserves canonical display names and adds stable `test_code` in normalization metadata. The registry-to-KBS boundary is:

```text
OCR raw name -> registry canonical test -> stable test_code -> optional KBS mapping
```

No `kbs_test_id` values were invented. If KBS later requires stable IDs, they should be added explicitly to registry data only when known.

## Known Limitations

- Registry context rules currently cover the percentage versus absolute CBC differential cases required by OCR-003.1.
- Multi-line row reconstruction and continuation-line merging remain out of scope.
- Existing unit/result/reference-range normalization remains unchanged.
- The legacy medical dictionary module remains in the repository for existing imports and unit dictionaries, but runtime medical test-name normalization now uses the registry.

## Exact Manual Commands

Registry validation:

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe scripts\validate_medical_registry.py
```

Unit tests:

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe -m pytest tests\unit -q
```

Manual four-image baseline:

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe scripts\run_manual_baseline.py --dataset-dir .\manual_dataset --output-root .\manual_baseline_output --lang ar --preprocessing-step enhanced --min-match-score 0.78 --y-tolerance 18 --continue-on-error
```

## Recommended OCR-004 Scope Only

OCR-004 should focus only on multi-line row reconstruction and continuation-line merging.
