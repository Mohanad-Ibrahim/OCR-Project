from __future__ import annotations

import secrets
from functools import lru_cache

from fastapi import Depends, Header

from api.config import APISettings, get_api_settings
from api.errors import APIError


@lru_cache(maxsize=1)
def get_settings() -> APISettings:
    return get_api_settings()


def require_internal_ocr_key(
    x_internal_ocr_key: str | None = Header(None, alias="X-Internal-OCR-Key"),
    settings: APISettings = Depends(get_settings),
) -> None:
    expected_key = settings.internal_ocr_key
    if expected_key and (x_internal_ocr_key is None or not secrets.compare_digest(x_internal_ocr_key, expected_key)):
        raise APIError(
            "internal_ocr_unauthorized",
            "A valid internal OCR key is required.",
            status_code=401,
        )

