from dataclasses import asdict
from typing import Any

from config.column_aliases import COLUMN_ALIASES
from core.models import ColumnMatch, OCRLine, OCRToken
from layout.line_reconstructor import group_tokens_into_lines
from layout.text_direction import (
    direction_from_tokens,
    logical_token_order,
    logical_text,
    text_direction_metadata,
)
from utils.geometry import box_center, merge_boxes
from utils.text import normalize_text, text_similarity


def best_column_alias_match(text: str, min_score: float = 0.78):
    best_key = None
    best_alias = None
    best_score = 0.0

    for column_key, aliases in COLUMN_ALIASES.items():
        for alias in aliases:
            score = text_similarity(text, alias)
            if score > best_score:
                best_key = column_key
                best_alias = alias
                best_score = score

    if best_score < min_score:
        return None, None, best_score

    return best_key, best_alias, best_score


def generate_ngrams(tokens: list[OCRToken], max_n: int = 3):
    ngrams = []
    ordered_tokens = logical_token_order(tokens)
    n = len(ordered_tokens)

    for size in range(1, max_n + 1):
        for i in range(0, n - size + 1):
            group = ordered_tokens[i:i + size]
            text = " ".join(t.text for t in group)
            ngrams.append((text, group))

    return ngrams


def resolve_duplicate_matches(matches: list[ColumnMatch]) -> list[ColumnMatch]:
    best_by_column = {}

    for match in matches:
        key = match.column_key

        if key not in best_by_column:
            best_by_column[key] = match
            continue

        old = best_by_column[key]
        old_len = len(normalize_text(old.matched_text).split())
        new_len = len(normalize_text(match.matched_text).split())

        if match.score > old.score:
            best_by_column[key] = match
        elif match.score == old.score and new_len > old_len:
            best_by_column[key] = match

    return sorted(best_by_column.values(), key=lambda m: m.x_center)


def find_column_matches_in_line(
    line: OCRLine,
    min_score: float = 0.78,
    max_ngram: int = 3,
) -> list[ColumnMatch]:
    matches: list[ColumnMatch] = []

    for phrase, phrase_tokens in generate_ngrams(line.tokens, max_n=max_ngram):
        column_key, alias, score = best_column_alias_match(phrase, min_score=min_score)

        if column_key is None:
            continue

        bbox = merge_boxes([t.bbox for t in phrase_tokens])
        cx, _ = box_center(bbox)

        matches.append(
            ColumnMatch(
                column_key=column_key,
                matched_text=phrase,
                matched_alias=alias,
                score=round(float(score), 4),
                x_center=cx,
                bbox=bbox,
                header_line_id=line.line_id,
            )
        )

    return resolve_duplicate_matches(matches)


def score_header_line(matches: list[ColumnMatch]) -> float:
    if not matches:
        return 0.0

    found_columns = {m.column_key for m in matches}
    important_bonus = 0

    if "test_name" in found_columns:
        important_bonus += 2
    if "result_value" in found_columns:
        important_bonus += 2
    if "reference_range" in found_columns:
        important_bonus += 1
    if "unit" in found_columns:
        important_bonus += 1

    avg_match_score = sum(m.score for m in matches) / len(matches)
    return len(found_columns) * 2 + important_bonus + avg_match_score


def add_column_boundaries(columns: dict[str, Any]) -> dict[str, Any]:
    if not columns:
        return columns

    ordered = sorted(columns.items(), key=lambda item: item[1]["x_center"])
    centers = [item[1]["x_center"] for item in ordered]

    for i, (_, col) in enumerate(ordered):
        if i == 0:
            left = 0
        else:
            left = (centers[i - 1] + centers[i]) / 2

        if i == len(ordered) - 1:
            right = None
        else:
            right = (centers[i] + centers[i + 1]) / 2

        col["x_min_estimated"] = left
        col["x_max_estimated"] = right

    return dict(ordered)


def infer_table_direction(header_line: OCRLine, columns: dict[str, Any]) -> dict[str, Any]:
    direction = direction_from_tokens(header_line.tokens)
    visual_order_ltr = [key for key, _ in sorted(columns.items(), key=lambda item: item[1]["x_center"])]
    visual_order_rtl = list(reversed(visual_order_ltr))
    return {
        "header_direction": direction,
        "header_script": text_direction_metadata(logical_text(header_line.tokens)).get("script"),
        "visual_column_order_ltr": visual_order_ltr,
        "visual_column_order_rtl": visual_order_rtl,
        "semantic_column_count": len(columns),
        "test_name_position": columns.get("test_name", {}).get("x_center"),
    }


def detect_header_columns(
    tokens: list[OCRToken],
    y_tolerance: int = 18,
    min_score: float = 0.78,
):
    lines = group_tokens_into_lines(tokens, y_tolerance=y_tolerance)
    candidates = []

    for line in lines:
        matches = find_column_matches_in_line(
            line=line,
            min_score=min_score,
            max_ngram=3,
        )
        line_score = score_header_line(matches)

        if matches:
            candidates.append({"line": line, "matches": matches, "score": line_score})

    if not candidates:
        return {
            "found": False,
            "reason": "No header line matched column aliases",
            "columns": {},
            "header_line": None,
            "candidate_lines": [],
            "lines": lines,
        }

    best = max(candidates, key=lambda item: item["score"])
    best_line: OCRLine = best["line"]
    best_matches: list[ColumnMatch] = best["matches"]

    columns = {
        match.column_key: {
            "x_center": match.x_center,
            "bbox": match.bbox,
            "matched_text": match.matched_text,
            "matched_alias": match.matched_alias,
            "score": match.score,
        }
        for match in best_matches
    }
    columns = add_column_boundaries(columns)
    direction_metadata = infer_table_direction(best_line, columns)

    return {
        "found": True,
        "header_line": {
            "line_id": best_line.line_id,
            "text": best_line.text,
            "bbox": best_line.bbox,
            "avg_confidence": best_line.avg_confidence,
            "score": round(float(best["score"]), 4),
            "cy": best_line.cy,
        },
        "columns": columns,
        "direction_metadata": direction_metadata,
        "candidate_lines": [
            {
                "line_id": item["line"].line_id,
                "text": logical_text(item["line"].tokens),
                "score": round(float(item["score"]), 4),
                "matches": [asdict(m) for m in item["matches"]],
                "direction": direction_from_tokens(item["line"].tokens),
            }
            for item in sorted(candidates, key=lambda x: x["score"], reverse=True)
        ],
        "lines": lines,
    }
