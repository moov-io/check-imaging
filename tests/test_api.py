import io
from unittest.mock import patch, MagicMock

import pytest
from fastapi.testclient import TestClient
from PIL import Image
import ollama

from schemas.schemas import Check


def _png_bytes():
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), "white").save(buf, format="PNG")
    return buf.getvalue()


def _sample_check():
    return Check.model_validate({
        "check_number": "0000",
        "date": "2026-01-01",
        "amount": {"numeric": 0.0, "written": "Zero and 00/100"},
        "payor": {"name": "Sample Payor"},
        "payee": {"name": "Sample Payee"},
        "bank": {"name": "Sample Bank"},
        "memo": None,
        "signature": None,
        "micr": {
            "routing_number": "000000000",
            "account_number": "000000000000",
            "check_number": "0000",
        },
    })


@pytest.fixture
def client(tmp_path):
    with patch("main.subprocess.Popen") as popen, \
            patch("main.TEMP_DIR_PATH", str(tmp_path)), \
            patch("helpers.helpers.TEMP_DIR_PATH", str(tmp_path)):
        popen.side_effect = FileNotFoundError("ollama")
        from main import app
        with TestClient(app) as test_client:
            yield test_client


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "OK"}


def test_openapi_includes_check_image(client):
    response = client.get("/openapi.json")
    assert response.status_code == 200
    paths = response.json()["paths"]
    assert "/check-image" in paths
    assert "post" in paths["/check-image"]
    fields = str(paths["/check-image"])
    assert "image_file" in fields or "image_url" in fields


def test_missing_image_returns_400(client):
    response = client.post("/check-image")
    assert response.status_code == 400
    assert response.json()["message"] == "Image Required"


def test_non_image_upload_returns_400(client):
    response = client.post(
        "/check-image",
        files={"image_file": ("readme.txt", b"not an image", "text/plain")},
    )
    assert response.status_code == 400
    assert response.json()["message"] == "Invalid image"


def test_both_inputs_returns_400(client):
    response = client.post(
        "/check-image",
        files={"image_file": ("sample.png", _png_bytes(), "image/png")},
        data={"image_url": "https://example.test/check.png"},
    )
    assert response.status_code == 400
    assert "only one" in response.json()["message"]


def test_successful_upload_returns_check(client, tmp_path):
    check = _sample_check()

    async def _result(path):
        return check

    with patch("app.v1.image_controller.get_check_data_from_image", _result), \
            patch("helpers.helpers.TEMP_DIR_PATH", str(tmp_path)):
        response = client.post(
            "/check-image",
            files={"image_file": ("sample.png", _png_bytes(), "image/png")},
        )
    assert response.status_code == 200
    body = response.json()
    assert body["check_number"] == "0000"
    assert body["bank"]["name"] == "Sample Bank"


def test_model_not_found_returns_503(client, tmp_path):
    with patch("helpers.helpers.TEMP_DIR_PATH", str(tmp_path)), \
            patch("helpers.helpers.ollama.chat") as chat:
        chat.side_effect = ollama.ResponseError(
            "model 'llava:7b' not found",
            status_code=404,
        )
        response = client.post(
            "/check-image",
            files={"image_file": ("sample.png", _png_bytes(), "image/png")},
        )
    assert response.status_code == 503
    assert response.json()["message"] == "The check image model is not available"


def test_unreadable_model_output_returns_400(client, tmp_path):
    with patch("helpers.helpers.TEMP_DIR_PATH", str(tmp_path)), \
            patch("helpers.helpers.ollama.chat") as chat:
        chat.return_value = {"message": MagicMock(content="not-json")}
        response = client.post(
            "/check-image",
            files={"image_file": ("sample.png", _png_bytes(), "image/png")},
        )
    assert response.status_code == 400
    assert response.json()["message"] == "Failed to parse check."


def test_default_cors_does_not_allow_any_origin(client):
    response = client.options(
        "/health",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "GET",
        },
    )
    # CORS middleware is off by default, so the preflight is not accepted.
    assert response.headers.get("access-control-allow-origin") != "*"
    assert response.headers.get("access-control-allow-credentials") != "true"


def test_does_not_start_ollama_serve_when_host_is_set(tmp_path, monkeypatch):
    monkeypatch.setenv("OLLAMA_HOST", "http://ollama.example:11434")
    with patch("main.subprocess.Popen") as popen, \
            patch("main.TEMP_DIR_PATH", str(tmp_path)), \
            patch("helpers.helpers.TEMP_DIR_PATH", str(tmp_path)):
        from main import app
        with TestClient(app) as test_client:
            assert test_client.get("/health").status_code == 200
        popen.assert_not_called()


def test_starts_ollama_serve_when_host_is_unset(tmp_path, monkeypatch):
    monkeypatch.delenv("OLLAMA_HOST", raising=False)
    process = MagicMock()
    with patch("main.subprocess.Popen", return_value=process) as popen, \
            patch("main.TEMP_DIR_PATH", str(tmp_path)), \
            patch("helpers.helpers.TEMP_DIR_PATH", str(tmp_path)):
        from main import app
        with TestClient(app) as test_client:
            assert test_client.get("/health").status_code == 200
        popen.assert_called_once_with(["ollama", "serve"])
        process.terminate.assert_called_once()
        process.wait.assert_called_once()


def test_starts_when_ollama_binary_is_missing(tmp_path, monkeypatch):
    monkeypatch.delenv("OLLAMA_HOST", raising=False)
    with patch("main.subprocess.Popen") as popen, \
            patch("main.TEMP_DIR_PATH", str(tmp_path)), \
            patch("helpers.helpers.TEMP_DIR_PATH", str(tmp_path)):
        popen.side_effect = FileNotFoundError("ollama")
        from main import app
        with TestClient(app) as test_client:
            assert test_client.get("/health").status_code == 200
        popen.assert_called_once_with(["ollama", "serve"])
