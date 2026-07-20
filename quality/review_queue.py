from __future__ import annotations

from typing import Any

from quality.config import severity_rank
from quality.reason_codes import reason_codes


def _item_sort_key(item: dict[str, Any]) -> tuple[int, int, int, int, str]:
    return (
        -severity_rank(item.get("severity")),
        -int(item.get("priority") or 0),
        int(item.get("page_number") or 0),
        int(item.get("row_order") or 0),
        str(item.get("row_id") or item.get("scope") or ""),
    )


def build_review_queue(result: dict[str, Any], max_items: int | None = None) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    document_quality = result.get("document_quality") or {}
    if document_quality.get("review_required") and document_quality.get("reasons"):
        items.append(
            {
                "scope": "document",
                "priority": document_quality.get("review_priority", 0),
                "severity": document_quality.get("highest_severity", "info"),
                "reason_codes": reason_codes(document_quality.get("reasons") or []),
            }
        )

    for page in result.get("pages") or []:
        page_quality = page.get("page_quality") or {}
        page_reason_codes = reason_codes(page_quality.get("reasons") or [])
        if page_quality.get("review_required") and any(code in page_reason_codes for code in ["page_failed", "page_partial", "high_review_row_ratio", "low_row_count"]):
            items.append(
                {
                    "scope": "page",
                    "page_number": page.get("page_number"),
                    "priority": page_quality.get("review_priority", 0),
                    "severity": page_quality.get("highest_severity", "info"),
                    "reason_codes": page_reason_codes,
                }
            )

    for row_order, row in enumerate(result.get("rows") or [], start=1):
        validation = row.get("validation") or {}
        row_quality = validation.get("row_quality") or {}
        if not row_quality.get("review_required"):
            continue
        items.append(
            {
                "scope": "row",
                "page_number": row.get("page_number"),
                "row_id": row.get("row_id"),
                "row_order": row_order,
                "priority": row_quality.get("review_priority", 0),
                "severity": row_quality.get("highest_severity", "info"),
                "reason_codes": reason_codes(row_quality.get("reasons") or []),
            }
        )

    items = sorted(items, key=_item_sort_key)
    if max_items is not None:
        critical = [item for item in items if item.get("severity") == "critical"]
        limited = items[:max_items]
        for item in critical:
            if item not in limited:
                limited.append(item)
        items = sorted(limited, key=_item_sort_key)
    for rank, item in enumerate(items, start=1):
        item["rank"] = rank
        item.pop("row_order", None)
    return items
