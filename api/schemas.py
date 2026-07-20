from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class APIErrorBody(BaseModel):
    code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class QualitySummary(BaseModel):
    score: float | None = Field(None, description="Quality score in the range 0-1.")
    grade: str | None = Field(None, description="Quality grade: excellent, good, fair, poor, unusable, or not_applicable.")
    review_required: bool = Field(False)
    review_priority: int | None = Field(None, description="Stable review priority from 0 to 100.")
    reason_codes: list[str] = Field(default_factory=list)


class PublicDocument(BaseModel):
    document_type: Literal["image", "pdf"]
    original_filename: str
    status: str
    classification: str
    language: str
    page_count: int


class PublicValue(BaseModel):
    raw: Any = None
    normalized: Any = None
    parsed: Any = None


class PublicUnit(BaseModel):
    raw: Any = None
    normalized: Any = None


class PublicReferenceRange(BaseModel):
    raw: Any = None
    normalized: Any = None
    parsed: Any = None


class PublicTest(BaseModel):
    row_id: str | int | None
    page_number: int | None = None
    source_type: str | None = Field(None, description="Extraction source such as pdf_native_text or ocr_rasterized_pdf.")
    original_test_name: str | None = None
    canonical_name: str | None = None
    test_code: str | None = None
    value: PublicValue
    unit: PublicUnit
    reference_range: PublicReferenceRange
    flag: Any = None
    confidence: dict[str, Any] = Field(default_factory=dict, description="Field confidence object with source, structural, semantic, and calibrated values. Source is null for native PDF text.")
    quality: dict[str, Any] = Field(default_factory=dict)
    review_status: str | None = None
    warnings: list[str] = Field(default_factory=list)


class PublicPage(BaseModel):
    page_number: int
    status: str
    classification: str
    source_type: str | None = None
    row_count: int = 0
    quality: dict[str, Any] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    errors: list[dict[str, Any]] = Field(default_factory=list)


class PublicOCRData(BaseModel):
    document: PublicDocument
    quality: QualitySummary
    pages: list[PublicPage] = Field(default_factory=list)
    tests: list[PublicTest] = Field(default_factory=list)
    review_queue: list[dict[str, Any]] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    diagnostics: dict[str, Any] | None = None


class SuccessEnvelope(BaseModel):
    success: Literal[True] = True
    request_id: str
    api_version: str
    response_contract_version: str
    response_profile: dict[str, Any] | None = None
    report: dict[str, Any] | None = None
    data: dict[str, Any] | None = None
    error: None = None


class ErrorEnvelope(BaseModel):
    success: Literal[False] = False
    request_id: str | None
    api_version: str
    response_contract_version: str
    response_profile: dict[str, Any] | None = None
    report: None = None
    error: APIErrorBody
