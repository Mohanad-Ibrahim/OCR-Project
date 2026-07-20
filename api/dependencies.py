from __future__ import annotations

from functools import lru_cache

from api.config import APISettings, get_api_settings


@lru_cache(maxsize=1)
def get_settings() -> APISettings:
    return get_api_settings()

