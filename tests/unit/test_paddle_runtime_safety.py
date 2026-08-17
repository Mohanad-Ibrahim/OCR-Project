import sys
from types import SimpleNamespace

import numpy as np
import pytest

from config.settings import AppSettings
from ocr import paddle_engine
from preprocessing import resize_to_max_side


def test_modern_paddle_constructor_disables_mkldnn(monkeypatch):
    captured = {}

    def fake_paddle_ocr(**kwargs):
        captured.update(kwargs)
        return object()

    monkeypatch.setattr(paddle_engine, "configure_paddle_runtime", lambda device: device)
    monkeypatch.setitem(sys.modules, "paddleocr", SimpleNamespace(PaddleOCR=fake_paddle_ocr))

    paddle_engine.create_paddle_engine(AppSettings(device="gpu:0", paddle_lang="ar"))

    assert captured["device"] == "gpu:0"
    assert captured["enable_mkldnn"] is False


def test_predict_failure_is_not_hidden_by_deprecated_legacy_fallback():
    class BrokenModernEngine:
        def predict(self, _image_path):
            raise NotImplementedError("oneDNN failure")

        def ocr(self, *_args, **_kwargs):
            raise AssertionError("legacy fallback must not run for a modern engine")

    with pytest.raises(RuntimeError, match="NotImplementedError.*oneDNN failure"):
        paddle_engine.run_paddle_ocr(
            "report.jpg",
            AppSettings(),
            ocr=BrokenModernEngine(),
        )


def test_legacy_engine_remains_supported():
    class LegacyEngine:
        def ocr(self, _image_path, cls=False):
            assert cls is False
            return [
                [
                    (
                        [[0, 0], [10, 0], [10, 10], [0, 10]],
                        ("HGB", 0.98),
                    )
                ]
            ]

    tokens = paddle_engine.run_paddle_ocr(
        "report.jpg",
        AppSettings(),
        ocr=LegacyEngine(),
    )

    assert len(tokens) == 1
    assert tokens[0].text == "HGB"


def test_ocr_working_image_is_capped_proportionally_at_4000_pixels():
    image = np.zeros((3024, 4032), dtype=np.uint8)

    resized = resize_to_max_side(image)

    assert resized.shape == (3000, 4000)
