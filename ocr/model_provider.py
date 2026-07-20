from __future__ import annotations

import importlib.util
import threading
from dataclasses import replace
from typing import Any

from config.settings import AppSettings
from ocr.paddle_engine import create_paddle_engine


AUTO_RECOGNIZER_LANGUAGE = "ar"


class OcrModelProvider:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._engines: dict[str, Any] = {}
        self._initialization_count: dict[str, int] = {}

    def get(self, settings: AppSettings, language: str = "auto"):
        key = self._cache_key(language)
        with self._lock:
            if key not in self._engines:
                model_language = AUTO_RECOGNIZER_LANGUAGE if language == "auto" else language
                self._engines[key] = create_paddle_engine(replace(settings, paddle_lang=model_language))
                self._initialization_count[key] = self._initialization_count.get(key, 0) + 1
            return self._engines[key]

    def status(self) -> dict[str, Any]:
        available = importlib.util.find_spec("paddleocr") is not None
        if self._engines:
            state = "initialized"
        elif available:
            state = "available_not_initialized"
        else:
            state = "unavailable"
        return {
            "status": state,
            "available": available,
            "initialized_models": sorted(self._engines),
        }

    def diagnostics(self) -> dict[str, Any]:
        return {
            "cached_models": sorted(self._engines),
            "initialization_count": dict(self._initialization_count),
            "auto_recognizer_language": AUTO_RECOGNIZER_LANGUAGE,
        }

    def clear_for_tests(self) -> None:
        with self._lock:
            self._engines.clear()
            self._initialization_count.clear()

    @staticmethod
    def _cache_key(language: str) -> str:
        return "auto_bilingual" if language == "auto" else language


MODEL_PROVIDER = OcrModelProvider()


def get_ocr_model(settings: AppSettings, language: str = "auto"):
    return MODEL_PROVIDER.get(settings, language=language)


def model_provider_status() -> dict[str, Any]:
    return MODEL_PROVIDER.status()


def model_provider_diagnostics() -> dict[str, Any]:
    return MODEL_PROVIDER.diagnostics()


def reset_model_provider_for_tests() -> None:
    MODEL_PROVIDER.clear_for_tests()
