# OCR-003 Implementation Report

## Status

PASS

## Files Changed

- `postprocessing/normalizers.py`
- `postprocessing/row_postprocessor.py`
- `postprocessing/row_roles.py`
- `tests/unit/test_ocr003_safe_normalization.py`
- `docs/OCR_003_MANUAL_RUN_GUIDE.md`
- `docs/OCR_003_IMPLEMENTATION_REPORT.md`

## Exact Defects Fixed

- Exact names such as `ALBUMIN` and `INORGANIC PHOSPHORUS` can no longer be overridden by unsafe fuzzy matches.
- `Haemotocrit`, `PACKED CELLS VOLUME`, `MCHC`, and `MCHC(MEAN CELL HB` now resolve through explicit safe aliases.
- Differential rows with `#` or absolute-count unit families now resolve to absolute-count canonical names.
- Differential rows with `%` unit context resolve to percentage canonical names.
- Known section headings, comments, narrative/footer rows, empty names, and punctuation-only OCR artifacts are rejected before medical normalization can create fake test names.

## Match Precedence Implemented

Medical test-name normalization now applies:

1. Exact canonical-name match.
2. Exact alias match.
3. Normalized exact alias match after safe punctuation and spacing cleanup.
4. Explicit context-aware differential alias match.
5. Conservative fuzzy match only when safety checks pass.
6. Raw value preservation with `unresolved` status when no safe match exists.

Exact and explicit alias matches beat fuzzy matches. Marker-aware alias matching prevents `%` and `#` variants from collapsing into the wrong differential canonical name.

## Non-Result Row Rules Added

Added `classify_row_role(...)` and `is_non_result_row(...)` to distinguish:

- `medical_result`
- `section_heading`
- `comment`
- `narrative`
- `footer`
- `noise`
- `unresolved`

Known headings include `DIFFERENTIAL COUNT`, `MORPHOLOGICAL EVALUATION`, `BLOOD COUNT WITHOUT INDICES`, `DIFFERENTIAL LEUCOCYTE COUNT`, `DIFFERENTIAL LEUCOCYTE COUNT (%)`, and `DIFFERENTIAL LEUCOCYTE COUNT (ABSOLUTE)`.

Known comment/narrative rows include `Comments`, `Anisocytosis`, platelet manual-correction notes, automated analyser notes, and `End Of Report`.

## Tests Added

Added deterministic unit coverage for:

- Safe exact and explicit medical-name normalization.
- Percentage versus absolute differential count context.
- Rejection of known section headings, comments, narrative/footer text, empty names, and punctuation-only noise.
- Fuzzy-safety behavior and raw unresolved-name preservation.
- Legitimate rows with missing unit/range not being rejected.
- Regression expectations using OCR-002 extracted outputs for `renal_01`, `cbc_01`, and `cbc_02`.

## Validation

Static validation:

```powershell
python -m py_compile postprocessing\normalizers.py postprocessing\row_roles.py postprocessing\row_postprocessor.py tests\unit\test_ocr003_safe_normalization.py
```

Result: PASS

Deterministic tests:

```powershell
python -m pytest tests\unit\test_ocr003_safe_normalization.py
```

Result: PASS, 37 passed

Relevant unit suite:

```powershell
python -m pytest tests\unit
```

Result: PASS, 52 passed

Runtime OCR was not executed for OCR-003.

## Expected Baseline Changes

- `renal_01`: `Albumin` and `Inorganic Phosphorus` should no longer map to `Albumin/Globulin Ratio`.
- `cbc_01`: `MORPHOLOGICAL EVALUATION` noise should be rejected, and the primary `MCHC` row should normalize to `Mean Corpuscular Hemoglobin Concentration`.
- `cbc_02`: `Haemotocrit` should normalize to `Hematocrit`, all five `#` differential rows should normalize to absolute-count canonical names, and `Comments` should be rejected.

## Known Limitations

- OCR-003 does not implement multi-line row reconstruction or continuation-line merging.
- Section/comment rejection is limited to known headings and known narrative phrases plus obvious empty or punctuation-only noise.
- Reference-range parsing and result-value extraction behavior are intentionally unchanged.

## Recommended OCR-004 Scope Only

OCR-004 should focus only on multi-line row reconstruction and continuation-line merging.
