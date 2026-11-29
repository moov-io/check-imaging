import asyncio
from unittest.mock import patch

import pytest
import requests
from fastapi import HTTPException

from helpers.helpers import image_upload_decorator


def test_url_is_downloaded_to_the_local_path(tmp_path):
    seen = {}

    def fake_download(url, output_path):
        seen["url"] = url
        seen["path"] = output_path
        return True

    @image_upload_decorator(image_required=True)
    async def endpoint(**kwargs):
        return kwargs

    with patch("helpers.helpers.TEMP_DIR_PATH", str(tmp_path)), \
            patch("helpers.helpers.download_file_from_url", fake_download), \
            patch("helpers.helpers._open_image_file", lambda path: object()):
        asyncio.run(endpoint(image_url="https://example.test/check.png"))

    assert seen["url"] == "https://example.test/check.png"
    assert seen["path"].endswith(".png")
    assert "example.test" not in seen["path"]
    assert str(tmp_path) in seen["path"]


def test_download_rejects_http_error_status(tmp_path):
    @image_upload_decorator(image_required=True)
    async def endpoint(**kwargs):
        return kwargs

    error = requests.HTTPError("404 Client Error")
    with patch("helpers.helpers.TEMP_DIR_PATH", str(tmp_path)), \
            patch("helpers.helpers.requests.get", side_effect=error):
        with pytest.raises(HTTPException) as exc_info:
            asyncio.run(endpoint(image_url="https://example.test/missing.png"))

    assert exc_info.value.status_code == 400
    assert exc_info.value.detail == "Unable to download image"


def test_download_happens_once(tmp_path):
    calls = {"count": 0}

    def fake_download(url, output_path):
        calls["count"] += 1
        return True

    @image_upload_decorator(image_required=True)
    async def endpoint(**kwargs):
        return kwargs

    with patch("helpers.helpers.TEMP_DIR_PATH", str(tmp_path)), \
            patch("helpers.helpers.download_file_from_url", fake_download), \
            patch("helpers.helpers._open_image_file", lambda path: object()):
        asyncio.run(endpoint(image_url="https://example.test/check.png"))

    assert calls["count"] == 1
