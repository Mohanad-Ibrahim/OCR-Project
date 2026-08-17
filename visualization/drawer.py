from typing import Any

import cv2

from core.models import RawTableRow


COLUMN_COLORS = {
    "test_name": (0, 180, 0),
    "result_value": (255, 120, 0),
    "reference_range": (180, 0, 180),
    "unit": (0, 180, 255),
    "flag": (0, 0, 255),
}


def draw_text_with_background(image, text, x, y, color):
    font = cv2.FONT_HERSHEY_SIMPLEX
    font_scale = 0.6
    thickness = 2

    (tw, th), baseline = cv2.getTextSize(text, font, font_scale, thickness)
    x = max(5, int(x))
    y = max(th + 8, int(y))

    cv2.rectangle(
        image,
        (x - 3, y - th - 6),
        (x + tw + 3, y + baseline + 2),
        (255, 255, 255),
        -1,
    )
    cv2.rectangle(
        image,
        (x - 3, y - th - 6),
        (x + tw + 3, y + baseline + 2),
        color,
        1,
    )
    cv2.putText(image, text, (x, y), font, font_scale, color, thickness, cv2.LINE_AA)


def draw_detected_columns(
    image,
    detection_result: dict[str, Any],
    draw_column_bounds: bool = True,
):
    annotated = image.copy()
    h, _ = annotated.shape[:2]

    if not detection_result["found"]:
        draw_text_with_background(annotated, "No header detected", 20, 40, (0, 0, 255))
        return annotated

    columns = detection_result["columns"]
    header_box = detection_result["header_line"]["bbox"]

    cv2.rectangle(
        annotated,
        (int(header_box[0]), int(header_box[1])),
        (int(header_box[2]), int(header_box[3])),
        (120, 120, 120),
        2,
    )
    draw_text_with_background(
        annotated,
        "Detected Header",
        int(header_box[0]),
        max(25, int(header_box[1]) - 10),
        (80, 80, 80),
    )

    for column_key, data in columns.items():
        color = COLUMN_COLORS.get(column_key, (0, 150, 255))
        cx = int(data["x_center"])

        if data.get("bbox") is not None:
            x1, y1, x2, y2 = [int(v) for v in data["bbox"]]
            cv2.rectangle(annotated, (x1, y1), (x2, y2), color, 2)
            cy = int((y1 + y2) / 2)
            label_x, label_y = x1, max(25, y1 - 8)
        else:
            # Inferred/synthetic column: no OCR-matched box exists. Anchor
            # the marker to the header row's own vertical extent instead.
            y1, y2 = int(header_box[1]), int(header_box[3])
            cy = int((y1 + y2) / 2)
            label_x, label_y = cx, max(25, y1 - 8)

        cv2.circle(annotated, (cx, cy), 4, color, -1)
        cv2.line(annotated, (cx, cy), (cx, h - 1), color, 2)

        label_suffix = " (inferred)" if data.get("inferred") else ""
        label = f"{column_key}: {data.get('matched_text') or 'n/a'}{label_suffix}"
        draw_text_with_background(annotated, label, label_x, label_y, color)

        if draw_column_bounds:
            x_min = data.get("x_min_estimated")
            x_max = data.get("x_max_estimated")

            if x_min is not None:
                cv2.line(annotated, (int(x_min), y2), (int(x_min), h - 1), (220, 220, 220), 1)
            if x_max is not None:
                cv2.line(annotated, (int(x_max), y2), (int(x_max), h - 1), (220, 220, 220), 1)

    return annotated


def draw_table_rows(image, rows: list[RawTableRow]):
    annotated = image.copy()

    for row in rows:
        x1, y1, x2, y2 = [int(v) for v in row.bbox]
        cv2.rectangle(annotated, (x1, y1), (x2, y2), (60, 180, 60), 1)
        draw_text_with_background(annotated, f"row {row.row_id}", x1, y1 - 5, (60, 120, 60))

    return annotated


def draw_columns_and_rows(
    image,
    detection_result: dict[str, Any],
    rows: list[RawTableRow],
    draw_column_bounds: bool = True,
    draw_row_boxes: bool = True,
):
    annotated = draw_detected_columns(
        image,
        detection_result,
        draw_column_bounds=draw_column_bounds,
    )

    if draw_row_boxes:
        for row in rows:
            x1, y1, x2, y2 = [int(v) for v in row.bbox]
            cv2.rectangle(annotated, (x1, y1), (x2, y2), (80, 180, 80), 1)
            draw_text_with_background(annotated, f"row {row.row_id}", x1, y1 - 5, (60, 120, 60))

    return annotated
