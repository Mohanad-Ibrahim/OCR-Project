# Synthetic Lab Dataset Guide

`generateTests.py` creates deterministic synthetic laboratory reports for OCR testing. The generated files are not real patient data and must not be used for diagnosis or medical interpretation.

## Coverage

Report types:

- CBC / Complete Blood Count
- Diabetes / Blood Sugar Panel

Languages:

- English
- Arabic logical Unicode text

Layouts:

- `simple`: borderless columns
- `bordered`: ruled table
- `compact`: compact laboratory layout with section title

## Variants

Every report can be generated as `clean` plus mobile-camera-like visual variants:

```text
rotation_left_light, rotation_right_light, rotation_left_heavy, rotation_right_heavy
perspective_light, perspective_heavy
shadow_light, shadow_heavy
blur_light, blur_heavy
gaussian_noise_light, gaussian_noise_heavy
low_contrast, high_contrast
underexposed, overexposed
jpeg_compression_light, jpeg_compression_heavy
partial_crop_light
mixed_easy, mixed_medium, mixed_hard
```

Distortion is visual only. Ground truth always stores the clean source values.

## CLI

Full default dataset:

```powershell
python generateTests.py --output-dir generated_lab_dataset --seed 2026 --all-variants --include-pdf --overwrite
```

Small development subset:

```powershell
python generateTests.py --report-types cbc --languages en --layouts simple --variants clean rotation_left_light mixed_hard --overwrite
```

Useful arguments:

- `--output-dir`: dataset root, default `generated_lab_dataset`
- `--seed`: deterministic seed, default `2026`
- `--languages en ar`
- `--report-types cbc diabetes`
- `--layouts simple bordered compact`
- `--variants clean mixed_easy`
- `--all-variants`
- `--reports-per-layout`
- `--image-width`
- `--image-height`
- `--include-pdf`
- `--overwrite`

## Folder Structure

```text
generated_lab_dataset/
  inputs/
    cbc/en/
    cbc/ar/
    diabetes/en/
    diabetes/ar/
  ground_truth/
    cbc/en/
    cbc/ar/
    diabetes/en/
    diabetes/ar/
  reports/
    native_pdf/
    image_pdf/
  metadata/
    generation_report.json
  manifest.json
```

## Ground Truth

Each generated image has one matching JSON file. Required row keys are:

- `test_name`
- `canonical_name`
- `test_code`
- `result_value`
- `unit`
- `reference_range`

Arabic `test_name` values are stored in logical Unicode order, not visual bidi order.

## Manifest

`manifest.json` contains one entry per generated image with relative paths, report type, language, layout, variant, difficulty, seed, width, height, and PDF paths when available.

## Extending

To add a report type, add a new `LabRow` list and register it in `REPORT_ROWS`, `REPORT_TYPES`, and `REPORT_TITLES`.

To add a distortion, add a deterministic `apply_*` function, register the variant in `ALL_VARIANTS`, set its `VARIANT_DIFFICULTY`, and route it in `apply_variant`.

## Manual Baseline Use

The generated dataset uses a manifest plus ground-truth files. For manual OCR experiments, pass selected generated images into the existing baseline workflow or copy a subset into the manual dataset structure expected by:

```powershell
python scripts\run_manual_baseline.py --dataset-dir .\manual_dataset --output-root .\manual_baseline_output --preprocessing-step auto
```

## Limitations

Synthetic mobile-like distortions are useful for deterministic regression testing, but they cannot replace real mobile photos. Real-world capture introduces device-specific optics, compression, focus behavior, shadows, document wear, and operator framing that still require later validation.
