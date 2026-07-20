# OCR-007 Implementation Report

## Status

PASS.

## Files Created

- `layout/text_direction.py`
- `tests/unit/test_ocr007_arabic_rtl.py`
- `docs/OCR_007_ARABIC_RTL_GUIDE.md`
- `docs/OCR_007_MANUAL_RUNTIME_GUIDE.md`
- `docs/OCR_007_IMPLEMENTATION_REPORT.md`

## Files Modified

- `config/column_aliases.py`
- `exporters/html_exporter.py`
- `exporters/json_exporter.py`
- `layout/header_detector.py`
- `layout/line_reconstructor.py`
- `layout/row_builder.py`
- `medical_registry/tests.v1.json`
- `pipeline.py`
- `postprocessing/dictionaries.py`
- `postprocessing/field_validation.py`
- `postprocessing/normalizers.py`
- `postprocessing/row_roles.py`
- `utils/text.py`

## LTR Assumptions Found

- Line reconstruction always sorted tokens by increasing x.
- Header n-grams were generated in visual LTR order.
- Row cell concatenation followed the incoming line token order.
- HTML output used no per-cell direction attributes.
- Numeric parsing only handled ASCII-style digits reliably.

## Fix Applied

Added `layout/text_direction.py` for Unicode-aware script detection, direction inference, Arabic/Persian digit normalization, conservative punctuation normalization, and logical token ordering.

Applied the new utilities in line reconstruction, header detection, and row building. Arabic lines now order tokens right-to-left by geometry, while structured numeric fields remain left-to-right by x so values and ranges are not reversed.

Added Arabic/bilingual header aliases and direction diagnostics. Semantic column inference remains based on matched column headers and x boundaries, so `test_name` can be rightmost.

Added Arabic aliases to the medical registry for CBC entries and a focused diabetes panel. Added Arabic unit aliases and Arabic/Persian digit parsing for result and reference-range validation.

JSON now includes optional row direction metadata and preserves Arabic user-facing test names beside canonical registry names. HTML remains UTF-8 and adds `dir` attributes for Arabic/RTL display.

## Tests Added

`tests/unit/test_ocr007_arabic_rtl.py` covers:

- Script and dominant direction detection.
- Arabic/Persian digit normalization.
- Conservative Arabic punctuation spacing.
- RTL logical token order without character reversal.
- Arabic RTL header detection with rightmost test-name column.
- Semantic row assignment in RTL geometry.
- Arabic multiline test-name continuation merging.
- CBC and diabetes Arabic registry aliases.
- Arabic units and reference ranges.
- Arabic textual and invalid result validation warnings.
- Arabic structural-row rejection.
- JSON direction metadata.
- Arabic user-facing test name preserved beside canonical registry name in JSON.
- Arabic flags and Unicode comparators.
- Document-level text direction summary.
- HTML UTF-8 and `dir` attributes.
- Warning de-duplication and review status.

## Validation

Commands:

```powershell
python -m pytest tests\unit -q
python scripts\validate_medical_registry.py
python -m py_compile layout\text_direction.py layout\line_reconstructor.py layout\header_detector.py layout\row_builder.py postprocessing\field_validation.py postprocessing\normalizers.py postprocessing\row_roles.py postprocessing\dictionaries.py exporters\json_exporter.py exporters\html_exporter.py
```

Results:

- OCR-007 focused tests: 23 passed.
- Unit suite: 297 passed.
- Registry validation: schema 1.0, 40 enabled tests, 273 aliases, 255 compact aliases, no conflicts.
- Syntax validation: passed.

## Runtime OCR

Runtime OCR was not executed, per ticket scope.

## Compatibility

OCR/preprocessing/PDF/API behavior was unchanged. OCR-003 through OCR-005 deterministic unit coverage remains passing as part of the full unit suite.

Preprocessing, PDF ingestion, API, frontend, KBS, diagnosis, and generated dataset files were unchanged.

## Known Limitations

OCR-007 reconstructs logical text from OCR tokens but does not fix incorrect OCR recognition, split glyphs, missing tokens, skew, or table extraction failures caused before post-OCR reconstruction. It does not infer clinical meaning from ranges or flags.

Recommended OCR-008 scope only: PDF ingestion hardening and page-level document orchestration, including native-text versus scanned PDF detection, deterministic page rendering, multi-page processing, per-page OCR results, provenance, aggregation, and PDF resource limits. Do not include diagnosis or KBS in OCR-008.
