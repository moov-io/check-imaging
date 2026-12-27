import asyncio
import datetime
import os
from unittest.mock import patch

import pytest
import requests
from fastapi import HTTPException

from wand.exceptions import TypeError as WandTypeError

from helpers.helpers import image_upload_decorator

import check_imaging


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
            patch("helpers.helpers.assert_safe_image_url"), \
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


def test_local_and_non_http_urls_are_rejected():
    from helpers.helpers import UnsafeImageURL, assert_safe_image_url

    urls = [
        "file:///tmp/sample.png",
        "gopher://example.com/x",
        "http://127.0.0.1/check.png",
        "http://localhost/check.png",
        "http://10.0.0.1/check.png",
        "http://192.168.1.10/check.png",
        "http://169.254.169.254/latest/meta-data",
        "http://[::1]/check.png",
    ]
    for url in urls:
        with pytest.raises(UnsafeImageURL):
            assert_safe_image_url(url)


def test_redirect_to_local_address_is_rejected(tmp_path):
    from helpers.helpers import UnsafeImageURL, download_file_from_url

    class FakeResponse:
        def __init__(self):
            self.is_redirect = True
            self.status_code = 302
            self.headers = {"Location": "http://127.0.0.1/secret.png"}
            self.content = b""

        def raise_for_status(self):
            return None

    with patch("helpers.helpers.assert_safe_image_url") as safe, \
            patch("helpers.helpers.requests.get", return_value=FakeResponse()):
        def _safe(url):
            if "127.0.0.1" in url:
                raise UnsafeImageURL("Unable to download image")
        safe.side_effect = _safe
        with pytest.raises(UnsafeImageURL):
            download_file_from_url("https://example.test/check.png", str(tmp_path / "out.png"))


def test_temp_file_is_removed_after_request(tmp_path):
    saved = {}

    @image_upload_decorator(image_required=True)
    async def endpoint(**kwargs):
        saved["path"] = kwargs["image_file_path"]
        assert os.path.exists(kwargs["image_file_path"])
        return kwargs

    class FakeFile:
        def read(self):
            from io import BytesIO
            from PIL import Image as PILImage
            buf = BytesIO()
            PILImage.new("RGB", (4, 4), "white").save(buf, format="PNG")
            return buf.getvalue()

    class FakeUpload:
        file = FakeFile()

    with patch("helpers.helpers.TEMP_DIR_PATH", str(tmp_path)):
        asyncio.run(endpoint(image_file=FakeUpload(), image_file_path=None))

    assert "path" in saved
    assert not os.path.exists(saved["path"])


SAMPLE_CHECK_FRONT = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "sample_check_front.jpg"
)


def test_x9_helper_converts_the_sample_image():
    with open(SAMPLE_CHECK_FRONT, "rb") as in_file:
        converted = check_imaging.format_check_image_for_x9(in_file, threshold=0.67)
    assert converted.getvalue()[:4] in (b"II*\x00", b"MM\x00*")


def _deposit_ticket_front():
    return check_imaging.create_deposit_ticket_front(
        "Sample Bank", datetime.date(2026, 1, 1), "Sample Payee",
        1, 10.00, 1, "123456780", "123456789",
    )


def test_deposit_ticket_front_raises_when_the_micr_font_is_not_listed(monkeypatch):
    monkeypatch.setattr(check_imaging, "fonts", lambda pattern: ["DejaVu-Sans-Bold"])
    with pytest.raises(RuntimeError, match="MICR"):
        _deposit_ticket_front()


def test_deposit_ticket_front_returns_a_tiff_when_the_micr_font_is_listed(monkeypatch):
    # ImageMagick matches font names without regard to case. Stub the
    # drawing, so the test does not need a MICR font on the host.
    monkeypatch.setattr(check_imaging, "fonts", lambda pattern: ["micr"])
    monkeypatch.setattr(check_imaging.Image, "annotate", lambda *args, **kwargs: None)
    result = _deposit_ticket_front()
    assert result.getvalue()[:4] in (b"II*\x00", b"MM\x00*")


def test_deposit_ticket_front_reports_a_micr_font_read_error(monkeypatch):
    monkeypatch.setattr(check_imaging, "fonts", lambda pattern: ["MICR"])

    def fail_with_font_error(self, text, *args, **kwargs):
        # Fail only for the MICR line, which starts with '$'.
        if str(text).startswith('$'):
            raise WandTypeError(
                "unable to read font `MICR' @ error/annotate.c/RenderFreetype/1660"
            )

    monkeypatch.setattr(check_imaging.Image, "annotate", fail_with_font_error)
    with pytest.raises(RuntimeError, match="MICR") as excinfo:
        _deposit_ticket_front()
    assert isinstance(excinfo.value.__cause__, WandTypeError)


def test_deposit_ticket_back_returns_a_tiff():
    result = check_imaging.create_deposit_ticket_back()
    assert result.getvalue()[:4] in (b"II*\x00", b"MM\x00*")


def test_deposit_ticket_front_passes_on_other_annotate_errors(monkeypatch):
    monkeypatch.setattr(check_imaging, "fonts", lambda pattern: ["MICR"])

    def fail_with_other_error(self, text, *args, **kwargs):
        if str(text).startswith('$'):
            raise WandTypeError("unable to read pixel cache @ error/cache.c")

    monkeypatch.setattr(check_imaging.Image, "annotate", fail_with_other_error)
    with pytest.raises(WandTypeError, match="pixel cache"):
        _deposit_ticket_front()
