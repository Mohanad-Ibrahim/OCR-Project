# Synthetic Lab Dataset Implementation Report

## Status

PARTIAL overall because generator implementation and tests pass, but native text PDF output requires optional package `fpdf`, which is not installed in the active environment. Per task constraints, no packages were installed. Image-based PDF output works through Pillow.

## Scope

Upgraded `generateTests.py` into a deterministic synthetic CBC and diabetes dataset generator. OCR pipeline behavior, PDF ingestion, API behavior, medical registry semantics, KBS, and OCR-007 Arabic reconstruction were not modified.

## Files Created

- `tests/unit/test_generate_lab_dataset.py`
- `docs/SYNTHETIC_LAB_DATASET_GUIDE.md`
- `docs/SYNTHETIC_LAB_DATASET_REPORT.md`

## Files Modified

- `generateTests.py`

## Generator Capabilities

Report types:

- CBC / Complete Blood Count
- Diabetes / Blood Sugar Panel

Languages:

- English
- Arabic

Layouts:

- `simple`
- `bordered`
- `compact`

Variants:

- 23 image variants including clean, rotation, perspective, shadow, blur, noise, contrast, exposure, JPEG compression, partial crop, and mixed difficulty variants.

The default full configuration generates:

```text
2 report types x 2 languages x 3 layouts x 23 variants = 276 images
```

## Data Integrity

Clean source English spelling was corrected. Known accidental source names such as `Hemogin`, `Red ood Cells`, `White Blood lls`, `Platets`, `Fting Blood Sugar`, `Sem Ceatinine`, and `Blod Urea Niogen` are rejected by generator validation.

Ground truth is derived only from clean structured source rows. Visual distortion never changes ground truth values.

## Validation

Generator validation checks:

- manifest input paths exist
- ground-truth paths exist
- required ground-truth row keys exist
- images are readable with OpenCV
- image dimensions are valid
- document IDs are unique
- relative paths do not escape the dataset root
- no known accidental spelling errors exist
- no duplicate variant exists for the same report/layout/language/instance
- Arabic JSON avoids visual bidi override characters

## Tests

Added `tests/unit/test_generate_lab_dataset.py` with 25 OCR-free tests covering deterministic output, seed changes, source data, Arabic logical text, variant metadata, distortion behavior, filtering, overwrite protection, manifest/ground-truth links, and summary counts.

Validation commands:

```powershell
python -m py_compile generateTests.py tests\unit\test_generate_lab_dataset.py
python -m pytest tests\unit\test_generate_lab_dataset.py -q
```

Focused generator result:

```text
25 passed
```

Small sample CLI run:

```powershell
python generateTests.py --output-dir generated_lab_dataset_sample --seed 2026 --report-types cbc --languages en --layouts simple --variants clean mixed_easy --include-pdf --overwrite
```

Sample output:

```text
Images: 2
PDFs: 1
Documents: 2
```

The sample generated one image-based PDF. Native text PDF generation was skipped and recorded as a failure because optional package `fpdf` is not installed in the active environment, and no packages were installed.

## Limitations

The images are synthetic approximations of mobile capture. Real phone photos are still required later for camera optics, autofocus, paper texture, real shadows, compression behavior, and user framing variability.
