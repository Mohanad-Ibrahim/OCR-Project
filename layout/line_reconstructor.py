from core.models import OCRLine, OCRToken
from layout.text_direction import logical_text, logical_token_order
from utils.geometry import avg_confidence, merge_boxes


def group_tokens_into_lines(tokens: list[OCRToken], y_tolerance: int = 18) -> list[OCRLine]:
    sorted_tokens = sorted(tokens, key=lambda t: t.cy)
    line_groups: list[list[OCRToken]] = []

    for token in sorted_tokens:
        placed = False

        for group in line_groups:
            group_cy = sum(t.cy for t in group) / len(group)
            if abs(token.cy - group_cy) <= y_tolerance:
                group.append(token)
                placed = True
                break

        if not placed:
            line_groups.append([token])

    lines: list[OCRLine] = []

    for line_id, group in enumerate(line_groups):
        group = logical_token_order(group)
        line_text = logical_text(group)
        line_bbox = merge_boxes([t.bbox for t in group])
        line_conf = avg_confidence(group)
        line_cy = sum(t.cy for t in group) / len(group)

        lines.append(
            OCRLine(
                line_id=line_id,
                text=line_text,
                tokens=group,
                bbox=line_bbox,
                avg_confidence=line_conf,
                cy=line_cy,
            )
        )

    return lines
