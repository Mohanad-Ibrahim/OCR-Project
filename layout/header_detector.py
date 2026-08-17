import re
from dataclasses import asdict
from difflib import SequenceMatcher
from statistics import median
from typing import Any

from config.column_aliases import COLUMN_ALIASES
from core.models import ColumnMatch, OCRLine, OCRToken
from layout.line_reconstructor import group_tokens_into_lines
from layout.text_direction import (
    direction_from_tokens,
    logical_token_order,
    logical_text,
    normalize_arabic_digits,
    text_direction_metadata,
)
from utils.geometry import box_center, merge_boxes
from utils.text import normalize_text


# A confident header must anchor on test_name plus at least two other
# distinct semantic columns. Fewer than that is exactly the failure mode
# that let single/double-word body fragments ("Normal Y 2.72", "c Result")
# win as headers.
REQUIRED_ANCHOR_COLUMN = "test_name"
MIN_CONFIDENT_COLUMNS = 3

# Ascending-x-position canonical order, used only to validate that matched
# columns are not scrambled relative to each other. unit/reference_range are
# treated as an interchangeable middle pair: real-world report templates
# swap their relative order without that indicating actual misalignment.
LTR_ORDER_GROUP = {"test_name": 0, "result_value": 1, "unit": 2, "reference_range": 2, "flag": 3}
RTL_ORDER_GROUP = {"flag": 0, "reference_range": 1, "unit": 1, "result_value": 2, "test_name": 3}

# Strict single-sequence canonical order (no interchangeable pair), used only
# for missing-interior-column detection where we need to name exactly which
# one column sits between two detected neighbors.
CANONICAL_ORDER_LTR = ["test_name", "result_value", "unit", "reference_range", "flag"]
CANONICAL_ORDER_RTL = ["flag", "reference_range", "unit", "result_value", "test_name"]

CONFIDENCE_SCORE_WEIGHT = 1.0
NUMERIC_CONTENT_PENALTY_WEIGHT = 3.0
ORDER_VIOLATION_PENALTY = 5.0
MISSING_COLUMN_GAP_RATIO = 1.6
MIN_RELIABLE_COLUMNS_FOR_INFERENCE = 4

NUMERIC_TOKEN_PATTERN = re.compile(r"^[+\-]?[\d.,%]+$")

# Header-alias matching only. Deliberately NOT shared with
# utils.text.text_similarity (used elsewhere for non-header text comparison)
# or postprocessing/normalizers.py's own similarity(): a short OCR token like
# "c" or "Y" should never be treated as a confident match for a long header
# alias like "component"/"analysis" purely because it's a substring of it.
MIN_HEADER_SUBSTRING_MATCH_LENGTH = 3


def header_text_similarity(a: str, b: str) -> float:
    """Similarity used only for scoring a token/phrase against a table-header
    column alias (see best_column_alias_match). Identical to the general
    text-similarity formula except the substring shortcut additionally
    requires both normalized strings to be at least
    MIN_HEADER_SUBSTRING_MATCH_LENGTH characters long, so single/short OCR
    tokens can no longer score 0.92 against a long alias purely by being a
    substring of it (e.g. "c" in "component", "Y" in "analysis")."""
    normalized_a = normalize_text(a)
    normalized_b = normalize_text(b)

    if not normalized_a or not normalized_b:
        return 0.0

    if normalized_a == normalized_b:
        return 1.0

    if (
        (normalized_a in normalized_b or normalized_b in normalized_a)
        and len(normalized_a) >= MIN_HEADER_SUBSTRING_MATCH_LENGTH
        and len(normalized_b) >= MIN_HEADER_SUBSTRING_MATCH_LENGTH
    ):
        return 0.92

    return SequenceMatcher(None, normalized_a, normalized_b).ratio()


def best_column_alias_match(text: str, min_score: float = 0.78):
    best_key = None
    best_alias = None
    best_score = 0.0

    for column_key, aliases in COLUMN_ALIASES.items():
        for alias in aliases:
            score = header_text_similarity(text, alias)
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


# Requirement 4: when two n-gram candidates for the SAME column tie (or
# nearly tie) on similarity score, prefer the smaller, more localized span
# rather than a wider one that merely happens to contain the alias word.
# This is the exact tie the mixed-script header bug depended on: a
# single-token phrase ("Test /الفحص") and an accidental 3-token phrase
# ("Unit Test /الفحص Reference range") both score 0.92 against "test" via
# the substring shortcut in header_text_similarity.
SCORE_TIE_EPSILON = 0.01


def _candidate_is_better(new: dict[str, Any], old: dict[str, Any]) -> bool:
    if abs(new["score"] - old["score"]) > SCORE_TIE_EPSILON:
        return new["score"] > old["score"]
    if new["token_count"] != old["token_count"]:
        return new["token_count"] < old["token_count"]
    if new["bbox_width"] != old["bbox_width"]:
        return new["bbox_width"] < old["bbox_width"]
    return new["avg_confidence"] > old["avg_confidence"]


def resolve_duplicate_matches(candidates: list[dict[str, Any]]) -> list[ColumnMatch]:
    """Pick exactly one winning match per semantic column -- the smallest
    meaningful span when scores tie (requirement 4) -- and never let two
    different columns keep overlapping OCR tokens (requirement 5)."""
    best_by_column: dict[str, dict[str, Any]] = {}

    for candidate in candidates:
        key = candidate["column_key"]
        existing = best_by_column.get(key)
        if existing is None or _candidate_is_better(candidate, existing):
            best_by_column[key] = candidate

    # Cross-column overlap guard: if two different columns' winning spans
    # still share an OCR token, the weaker of the two loses its claim rather
    # than silently coexisting with an overlapping match.
    ranked_winners = sorted(
        best_by_column.values(),
        key=lambda c: (-c["score"], c["token_count"], c["bbox_width"], -c["avg_confidence"]),
    )
    accepted: list[dict[str, Any]] = []
    claimed_token_ids: set[int] = set()
    for candidate in ranked_winners:
        if candidate["token_ids"] & claimed_token_ids:
            continue
        accepted.append(candidate)
        claimed_token_ids |= candidate["token_ids"]

    matches = [
        ColumnMatch(
            column_key=c["column_key"],
            matched_text=c["matched_text"],
            matched_alias=c["matched_alias"],
            score=c["score"],
            x_center=c["x_center"],
            bbox=c["bbox"],
            header_line_id=c["header_line_id"],
        )
        for c in accepted
    ]
    return sorted(matches, key=lambda m: m.x_center)


def find_column_matches_in_line(
    line: OCRLine,
    min_score: float = 0.78,
    max_ngram: int = 3,
) -> list[ColumnMatch]:
    candidates: list[dict[str, Any]] = []

    for phrase, phrase_tokens in generate_ngrams(line.tokens, max_n=max_ngram):
        column_key, alias, score = best_column_alias_match(phrase, min_score=min_score)

        if column_key is None:
            continue

        # Requirement 2: a single-word alias ("test", "result", "unit") must
        # only match inside one OCR token. It may still match a single token
        # whose own text contains multiple words (e.g. a mixed-script
        # "Test /الفحص" token), but it must never claim a phrase built from
        # more than one OCR token just because the wider phrase happens to
        # contain that word as a substring.
        if len(normalize_text(alias).split()) == 1 and len(phrase_tokens) > 1:
            continue

        bbox = merge_boxes([t.bbox for t in phrase_tokens])
        cx, _ = box_center(bbox)
        confidences = [t.confidence for t in phrase_tokens if t.confidence is not None]

        candidates.append(
            {
                "column_key": column_key,
                "matched_text": phrase,
                "matched_alias": alias,
                "score": round(float(score), 4),
                "x_center": cx,
                "bbox": bbox,
                "bbox_width": max(1, bbox[2] - bbox[0]),
                "token_count": len(phrase_tokens),
                "avg_confidence": (sum(confidences) / len(confidences)) if confidences else 0.0,
                "token_ids": frozenset(id(t) for t in phrase_tokens),
                "header_line_id": line.line_id,
            }
        )

    return resolve_duplicate_matches(candidates)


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


def _is_purely_numeric_token(text: str | None) -> bool:
    value = normalize_arabic_digits(text or "").strip()
    return bool(value) and bool(NUMERIC_TOKEN_PATTERN.fullmatch(value))


def numeric_content_penalty(line: OCRLine) -> float:
    """Penalize lines that are mostly bare numbers/body data rather than
    header label words (e.g. a data row that happened to fuzzy-match a
    couple of column aliases)."""
    tokens = line.tokens
    if not tokens:
        return 0.0
    numeric_count = sum(1 for token in tokens if _is_purely_numeric_token(token.text))
    ratio = numeric_count / len(tokens)
    return ratio * NUMERIC_CONTENT_PENALTY_WEIGHT


def is_confident_candidate(matches: list[ColumnMatch]) -> bool:
    found_columns = {m.column_key for m in matches}
    return REQUIRED_ANCHOR_COLUMN in found_columns and len(found_columns) >= MIN_CONFIDENT_COLUMNS


def physical_order_valid(matches: list[ColumnMatch], direction: str) -> bool:
    """Reject candidates whose matched columns are scrambled relative to the
    expected physical layout for the detected direction. unit/reference_range
    are treated as an interchangeable middle pair (real templates vary)."""
    if len(matches) < 2:
        return True

    order_map = RTL_ORDER_GROUP if direction == "rtl" else LTR_ORDER_GROUP
    ordered = sorted(matches, key=lambda m: m.x_center)
    groups = [order_map[m.column_key] for m in ordered if m.column_key in order_map]

    return all(groups[i] <= groups[i + 1] for i in range(len(groups) - 1))


def resolve_missing_interior_columns(
    columns: dict[str, Any],
    direction: str,
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """When exactly one interior column is missing between two x-adjacent
    detected columns, either infer it (conservatively, only with strong
    geometric evidence) or carve out an explicit ambiguous gap that belongs
    to neither neighbor. Never silently widens a real column to cover a
    genuinely missing column's territory.

    Returns (augmented_columns_including_temporary_gap_markers, pending_gap_info).
    Gap markers are resolved to real boundaries by add_column_boundaries and
    then stripped by the caller.
    """
    if len(columns) < 2:
        return dict(columns), {}

    canonical = CANONICAL_ORDER_RTL if direction == "rtl" else CANONICAL_ORDER_LTR
    ordered = sorted(columns.items(), key=lambda item: item[1]["x_center"])
    keys_present = [key for key, _ in ordered]

    if any(key not in canonical for key in keys_present):
        return dict(columns), {}

    canonical_positions = [canonical.index(key) for key in keys_present]
    if canonical_positions != sorted(canonical_positions):
        # Order already looks scrambled; inference logic assumes a coherent
        # order and should not guess in that situation.
        return dict(columns), {}

    gaps = []
    for i in range(len(ordered) - 1):
        key_a, col_a = ordered[i]
        key_b, col_b = ordered[i + 1]
        gaps.append(
            {
                "key_a": key_a,
                "key_b": key_b,
                "idx_a": canonical_positions[i],
                "idx_b": canonical_positions[i + 1],
                "gap_size": col_b["x_center"] - col_a["x_center"],
            }
        )

    normal_gaps = [g["gap_size"] for g in gaps if g["idx_b"] - g["idx_a"] == 1]
    normal_spacing = median(normal_gaps) if normal_gaps else None
    reliable_column_count = len(columns)

    augmented = dict(columns)
    pending_gaps: dict[str, dict[str, Any]] = {}

    for gap in gaps:
        if gap["idx_b"] - gap["idx_a"] != 2:
            continue  # 1 => normal adjacency, >2 => more than one missing (too ambiguous to infer)

        missing_key = canonical[gap["idx_a"] + 1]
        center_a = columns[gap["key_a"]]["x_center"]
        center_b = columns[gap["key_b"]]["x_center"]
        inferred_center = (center_a + center_b) / 2

        gap_is_large = normal_spacing is not None and gap["gap_size"] >= normal_spacing * MISSING_COLUMN_GAP_RATIO
        plausible_position = center_a < inferred_center < center_b
        eligible_for_inference = (
            reliable_column_count >= MIN_RELIABLE_COLUMNS_FOR_INFERENCE
            and gap_is_large
            and plausible_position
        )

        if eligible_for_inference:
            augmented[missing_key] = {
                "x_center": inferred_center,
                "bbox": None,
                "matched_text": None,
                "matched_alias": None,
                "score": 0.0,
                "inferred": True,
                "needs_review": True,
            }
        else:
            gap_key = f"__gap_{gap['key_a']}_{gap['key_b']}"
            augmented[gap_key] = {
                "x_center": inferred_center,
                "bbox": None,
                "matched_text": None,
                "matched_alias": None,
                "score": 0.0,
            }
            pending_gaps[gap_key] = {
                "between": [gap["key_a"], gap["key_b"]],
                "missing_column_guess": missing_key,
                "reason": (
                    "insufficient_reliable_columns"
                    if reliable_column_count < MIN_RELIABLE_COLUMNS_FOR_INFERENCE
                    else "gap_not_large_enough"
                    if not gap_is_large
                    else "implausible_position"
                ),
            }

    return augmented, pending_gaps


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


def _merge_matches(matches_a: list[ColumnMatch], matches_b: list[ColumnMatch]) -> list[ColumnMatch]:
    combined: dict[str, ColumnMatch] = {}
    for match in list(matches_a) + list(matches_b):
        existing = combined.get(match.column_key)
        if existing is None or match.score > existing.score:
            combined[match.column_key] = match
    return list(combined.values())


def build_composite_candidates(
    single_candidates: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Conservatively merge column matches from pairs of nearby reconstructed
    lines into one composite header, for the case where camera perspective
    split the real header across two adjacent physical lines. Never merges
    arbitrary/far-apart lines, never merges lines whose combined columns
    conflict or violate physical order, and always requires the same
    confidence bar (test_name + 2 more columns) as a single-line header."""
    if len(single_candidates) < 2:
        return []

    sorted_candidates = sorted(single_candidates, key=lambda c: c["line"].cy)
    heights = [max(1.0, c["line"].bbox[3] - c["line"].bbox[1]) for c in sorted_candidates]
    median_height = median(heights) if heights else 20.0
    # Adaptive local header band: generous enough to catch a perspective
    # split of the same physical header row, not so generous it reaches
    # unrelated table rows further down the page.
    band = max(median_height * 3.0, 40.0)

    composites: list[dict[str, Any]] = []

    for i in range(len(sorted_candidates)):
        for j in range(i + 1, len(sorted_candidates)):
            cand_a, cand_b = sorted_candidates[i], sorted_candidates[j]
            line_a, line_b = cand_a["line"], cand_b["line"]

            vertical_gap = abs(line_a.cy - line_b.cy)
            if vertical_gap > band:
                continue

            a_by_key = {m.column_key: m for m in cand_a["matches"]}
            b_by_key = {m.column_key: m for m in cand_b["matches"]}
            conflict = any(
                abs(a_by_key[key].x_center - b_by_key[key].x_center) > band * 4
                for key in set(a_by_key) & set(b_by_key)
            )
            if conflict:
                continue

            merged_matches = _merge_matches(cand_a["matches"], cand_b["matches"])
            if not is_confident_candidate(merged_matches):
                continue

            direction = direction_from_tokens(list(line_a.tokens) + list(line_b.tokens))
            if not physical_order_valid(merged_matches, direction):
                continue

            span = max(line_a.bbox[3], line_b.bbox[3]) - min(line_a.bbox[1], line_b.bbox[1])
            span_penalty = max(0.0, (span - band) / band) * 2.0
            numeric_penalty = numeric_content_penalty(line_a) + numeric_content_penalty(line_b)
            avg_confidence = ((line_a.avg_confidence or 0.0) + (line_b.avg_confidence or 0.0)) / 2
            base_score = score_header_line(merged_matches)
            score = base_score + avg_confidence * CONFIDENCE_SCORE_WEIGHT - numeric_penalty - span_penalty

            composites.append(
                {
                    "composite": True,
                    "source_lines": [line_a, line_b],
                    "matches": merged_matches,
                    "score": score,
                    "confident": True,
                    "order_valid": True,
                    "vertical_span": span,
                    "rejection_reason": None,
                }
            )

    return composites


def detect_header_columns(
    tokens: list[OCRToken],
    y_tolerance: int = 18,
    min_score: float = 0.78,
):
    lines = group_tokens_into_lines(tokens, y_tolerance=y_tolerance)
    single_candidates = []

    for line in lines:
        matches = find_column_matches_in_line(
            line=line,
            min_score=min_score,
            max_ngram=3,
        )

        if not matches:
            continue

        direction = direction_from_tokens(line.tokens)
        order_valid = physical_order_valid(matches, direction)
        confident = is_confident_candidate(matches)
        penalty = numeric_content_penalty(line)
        confidence_bonus = (line.avg_confidence or 0.0) * CONFIDENCE_SCORE_WEIGHT
        order_penalty = 0.0 if order_valid else ORDER_VIOLATION_PENALTY
        score = score_header_line(matches) + confidence_bonus - penalty - order_penalty

        rejection_reason = None
        if not confident:
            rejection_reason = "insufficient_distinct_columns"
        elif not order_valid:
            rejection_reason = "physical_order_violation"

        single_candidates.append(
            {
                "line": line,
                "matches": matches,
                "score": score,
                "confident": confident,
                "order_valid": order_valid,
                "composite": False,
                "rejection_reason": rejection_reason,
            }
        )

    composite_candidates = build_composite_candidates(single_candidates)
    all_candidates = single_candidates + composite_candidates
    confident_candidates = [c for c in all_candidates if c["confident"] and c["order_valid"]]

    candidate_lines_report = [
        {
            "line_id": (item["line"].line_id if not item["composite"] else None),
            "source_line_ids": (
                [item["line"].line_id] if not item["composite"] else [line.line_id for line in item["source_lines"]]
            ),
            "text": (
                logical_text(item["line"].tokens)
                if not item["composite"]
                else " | ".join(logical_text(line.tokens) for line in item["source_lines"])
            ),
            "score": round(float(item["score"]), 4),
            "matches": [asdict(m) for m in item["matches"]],
            "direction": (
                direction_from_tokens(item["line"].tokens)
                if not item["composite"]
                else direction_from_tokens([t for line in item["source_lines"] for t in line.tokens])
            ),
            "composite": item["composite"],
            "confident": item["confident"],
            "order_valid": item["order_valid"],
            "rejection_reason": item["rejection_reason"],
        }
        for item in sorted(all_candidates, key=lambda x: x["score"], reverse=True)
    ]

    if not confident_candidates:
        return {
            "found": False,
            "reason": "No reliable header candidate (need test_name plus 2+ columns in valid physical order)",
            "columns": {},
            "header_line": None,
            "ambiguous_gaps": [],
            "candidate_lines": candidate_lines_report,
            "lines": lines,
        }

    best = max(confident_candidates, key=lambda item: item["score"])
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

    if best["composite"]:
        source_lines = best["source_lines"]
        direction = direction_from_tokens([t for line in source_lines for t in line.tokens])
    else:
        direction = direction_from_tokens(best["line"].tokens)

    columns, pending_gaps = resolve_missing_interior_columns(columns, direction)
    columns = add_column_boundaries(columns)

    ambiguous_gaps = []
    for gap_key, info in pending_gaps.items():
        gap_column = columns.pop(gap_key, None)
        if gap_column is not None:
            ambiguous_gaps.append(
                {
                    **info,
                    "x_min": gap_column["x_min_estimated"],
                    "x_max": gap_column["x_max_estimated"],
                }
            )

    if best["composite"]:
        source_lines = best["source_lines"]
        header_bbox = merge_boxes([line.bbox for line in source_lines])
        header_cy = max(line.cy for line in source_lines)
        header_line_info = {
            "line_id": source_lines[0].line_id,
            "source_line_ids": [line.line_id for line in source_lines],
            "text": " | ".join(logical_text(line.tokens) for line in source_lines),
            "bbox": header_bbox,
            "avg_confidence": sum(line.avg_confidence or 0.0 for line in source_lines) / len(source_lines),
            "score": round(float(best["score"]), 4),
            "cy": header_cy,
            "composite": True,
            "vertical_span": best["vertical_span"],
        }
        direction_metadata_line = OCRLine(
            line_id=-1,
            text=header_line_info["text"],
            tokens=[t for line in source_lines for t in line.tokens],
            bbox=header_bbox,
            avg_confidence=header_line_info["avg_confidence"],
            cy=header_cy,
        )
    else:
        best_line: OCRLine = best["line"]
        header_line_info = {
            "line_id": best_line.line_id,
            "source_line_ids": [best_line.line_id],
            "text": best_line.text,
            "bbox": best_line.bbox,
            "avg_confidence": best_line.avg_confidence,
            "score": round(float(best["score"]), 4),
            "cy": best_line.cy,
            "composite": False,
        }
        direction_metadata_line = best_line

    direction_metadata = infer_table_direction(direction_metadata_line, columns)

    return {
        "found": True,
        "header_line": header_line_info,
        "columns": columns,
        "ambiguous_gaps": ambiguous_gaps,
        "direction_metadata": direction_metadata,
        "candidate_lines": candidate_lines_report,
        "lines": lines,
    }
