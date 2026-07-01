# Lab OCR Table Row Builder

This project is the split version of the original single-file script.
It runs PaddleOCR, reconstructs text lines from bounding boxes, detects table header columns, builds table rows, and saves JSON plus annotated images.

## Structure

```text
lab_ocr_split_project/
  main.py
  pipeline.py
  requirements.txt
  config/
    settings.py
    column_aliases.py
  core/
    models.py
  io_utils/
    image_io.py
  utils/
    text.py
    geometry.py
  ocr/
    paddle_engine.py
  layout/
    line_reconstructor.py
    header_detector.py
    row_builder.py
  visualization/
    drawer.py
  exporters/
    json_exporter.py
```

## Install

```bash
pip install -r requirements.txt
```

For GPU you may need the PaddlePaddle GPU package that matches your CUDA/cuDNN versions.

## Run

```bash
python main.py --image 1.jpeg --output ./table_row_building_output1 --device cpu --lang ar
```

Useful parameters:

```bash
python main.py --image report.jpeg --output ./out --device cpu --lang ar --min-match-score 0.78 --y-tolerance 18
```

## Outputs

The output directory contains:

- `table_rows_result.json`
- `ocr_tokens.json`
- `annotated_columns.png`
- `annotated_rows.png`
- `annotated_columns_and_rows.png`
