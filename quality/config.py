from __future__ import annotations

from dataclasses import dataclass


SEVERITY_ORDER = {
    "info": 0,
    "low": 1,
    "medium": 2,
    "high": 3,
    "critical": 4,
}


@dataclass(frozen=True)
class QualityConfig:
    source_excellent_threshold: float = 0.98
    source_strong_threshold: float = 0.93
    source_moderate_threshold: float = 0.85
    source_weak_threshold: float = 0.70
    field_excellent_threshold: float = 0.90
    field_good_threshold: float = 0.75
    field_fair_threshold: float = 0.55
    field_poor_threshold: float = 0.30
    page_high_review_ratio: float = 0.30
    document_high_review_ratio: float = 0.35
    max_review_queue_items: int | None = None


DEFAULT_QUALITY_CONFIG = QualityConfig()


def grade_from_score(score: float) -> str:
    if score >= 0.90:
        return "excellent"
    if score >= 0.75:
        return "good"
    if score >= 0.55:
        return "fair"
    if score >= 0.30:
        return "poor"
    return "unusable"


def severity_rank(severity: str | None) -> int:
    return SEVERITY_ORDER.get(str(severity or "info"), 0)

