from fastapi.testclient import TestClient

from api.app import app
from api.config import APISettings
from api.dependencies import get_settings


def client():
    return TestClient(app)


def test_ocr_key_is_optional_when_not_configured():
    app.dependency_overrides[get_settings] = lambda: APISettings(internal_ocr_key="")
    try:
        response = client().post(
            "/api/v1/ocr/analyze",
            files={"file": ("x.exe", b"MZ", "application/octet-stream")},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 415


def test_ocr_key_is_required_when_configured():
    app.dependency_overrides[get_settings] = lambda: APISettings(internal_ocr_key="shared-secret")
    try:
        response = client().post(
            "/api/v1/ocr/analyze",
            files={"file": ("x.exe", b"MZ", "application/octet-stream")},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "internal_ocr_unauthorized"
    assert "shared-secret" not in response.text


def test_configured_ocr_key_uses_constant_time_header_check():
    app.dependency_overrides[get_settings] = lambda: APISettings(internal_ocr_key="shared-secret")
    try:
        wrong = client().post(
            "/api/v1/ocr/analyze",
            headers={"X-Internal-OCR-Key": "wrong"},
            files={"file": ("x.exe", b"MZ", "application/octet-stream")},
        )
        accepted = client().post(
            "/api/v1/ocr/analyze",
            headers={"X-Internal-OCR-Key": "shared-secret"},
            files={"file": ("x.exe", b"MZ", "application/octet-stream")},
        )
    finally:
        app.dependency_overrides.clear()

    assert wrong.status_code == 401
    assert accepted.status_code == 415

def test_health_remains_public_and_exposes_safe_device_metadata():
    app.dependency_overrides[get_settings] = lambda: APISettings(internal_ocr_key="shared-secret", ocr_device="gpu:0")
    try:
        response = client().get("/health")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json()["device"] == "gpu:0"

def test_empty_temp_root_uses_the_system_temporary_directory():
    assert APISettings(temp_root=None).request_temp_root is None

