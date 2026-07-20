# OCR-006.3 Rollback Report

## Status

PASS.

## OCR-006.3 Files Removed

- `document_geometry.py`
- `tests/unit/test_ocr0063_document_geometry.py`
- `docs/OCR_006_3_DOCUMENT_GEOMETRY_GUIDE.md`
- `docs/OCR_006_3_IMPLEMENTATION_REPORT.md`
- `docs/OCR_006_3_MANUAL_RUNTIME_GUIDE.md`

## OCR-006.3 Modifications Reverted

- `preprocessing.py`

The preprocessing flow was restored to the OCR-007-compatible implementation:

1. Save original image.
2. Run existing `find_document_contour`.
3. Use existing `perspective_transform` only when a four-point contour is found.
4. Otherwise write `06_warped_fallback_original.png`.
5. Continue existing gray, shadow removal, contrast, adaptive, Otsu, and sharpened steps.

Removed behavior:

- robust document-geometry candidate detection
- candidate scoring
- deskew-only fallback
- document-geometry diagnostics JSON
- geometry debug overlays
- OCR-006.3-only safety limits

## Files Intentionally Preserved

OCR-007 and earlier files were preserved, including:

- Arabic/RTL text-direction utilities
- Arabic and bilingual header aliases
- Arabic/Persian digit normalization
- Arabic CBC and diabetes registry aliases
- JSON direction metadata
- HTML RTL display support
- anchored rows and column-aware field alignment
- adaptive preprocessing framework from OCR-006

## OCR-007 Confirmation

OCR-007 remains intact. The OCR-007 deterministic tests remain part of the full unit suite.

## Tests Performed

Commands:

```powershell
python -m pytest tests\unit -q
python scripts\validate_medical_registry.py
python -m py_compile preprocessing.py
```

## Results

- Full unit suite: 297 passed.
- Registry validation: schema 1.0, 40 enabled tests, 273 aliases, 255 compact aliases, no conflicts.
- Syntax validation: `python -m py_compile preprocessing.py` passed.

## Tests Not Performed

Runtime OCR was not executed. The full generated synthetic dataset was not run.

## Runtime OCR Status

Not executed by Codex.

## Known Limitation

Perspective-distorted or strongly tilted photographed documents are again unsupported or unreliable after rollback. The project is intentionally restored to the stable OCR-007 behavior.

## Unrelated Work

No unrelated work was reverted.
