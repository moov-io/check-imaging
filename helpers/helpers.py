import io
import ipaddress
import os
import socket
from typing import Callable
from functools import wraps
from urllib.parse import urljoin, urlparse
from uuid import uuid4
import pillow_avif
from PIL import Image, ImageOps, UnidentifiedImageError
from pillow_heif import register_heif_opener
import requests
from fastapi import HTTPException
from fastapi.concurrency import run_in_threadpool
import ollama
from schemas.schemas import Check
from core.config import TEMP_DIR_PATH

register_heif_opener()

MODEL_NAME = 'llava:7b'
MODEL_UNAVAILABLE = 'The check image model is not available'


class UnsafeImageURL(ValueError):
    """Raised when an image URL is not a public HTTP(S) address."""


def assert_safe_image_url(url):
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise UnsafeImageURL("Unable to download image")
    host = parsed.hostname.strip("[]").lower()
    if host in {"localhost", "metadata.google.internal"} or host.endswith(
        (".local", ".localhost")
    ):
        raise UnsafeImageURL("Unable to download image")
    try:
        infos = socket.getaddrinfo(host, parsed.port or 0, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise UnsafeImageURL("Unable to download image") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global:
            raise UnsafeImageURL("Unable to download image")


def download_file_from_url(url, output_path):
    '''
        Download file from URL
    '''
    current = url
    for _ in range(5):
        assert_safe_image_url(current)
        response = requests.get(
            current, stream=True, timeout=10, allow_redirects=False
        )
        if response.is_redirect:
            location = response.headers.get("Location")
            if not location:
                response.raise_for_status()
                raise requests.HTTPError("Redirect without Location", response=response)
            current = urljoin(current, location)
            continue
        response.raise_for_status()
        with open(output_path, 'wb') as file:
            file.write(response.content)
        print(f"File downloaded as {output_path}")
        return True
    raise requests.HTTPError("Too many redirects")


def url_to_image(url:str) -> Image.Image:
    if not url:
        return None

    try:
        assert_safe_image_url(url)
        response = requests.get(url, timeout=5, verify=True)
        response.raise_for_status()

        # Load the image data into a PIL Image object
        image = Image.open(io.BytesIO(response.content))
        image = ImageOps.exif_transpose(image)

        return image
    except:
        return None

def _open_image_file(path):
    try:
        image_data = Image.open(path)
        image_data = ImageOps.exif_transpose(image_data)
        return image_data
    except (UnidentifiedImageError, OSError) as exc:
        raise HTTPException(status_code=400, detail="Invalid image") from exc


def _remove_temp_file(path):
    try:
        os.remove(path)
    except FileNotFoundError:
        pass
    except OSError as exc:
        print(f"Unable to remove temporary file {path}: {exc}")


def image_upload_decorator(
    image_required: bool = False,
    image_file_param_name:str="image_file",
    image_url_param_name:str="image_url",
    image_file_path_name:str="image_file_path",
    image_obj_name:str="image_obj"):
    def decorator(func: Callable):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            asset_id = kwargs.get('asset_id') or str(uuid4())

            image_file = kwargs.get(image_file_param_name)
            image_url = kwargs.get(image_url_param_name)

            input_filename = asset_id + '.png'
            image_file_path = os.path.join(TEMP_DIR_PATH, input_filename)
            image_data = None

            try:
                if image_file and image_url:
                    raise HTTPException(
                        status_code=400,
                        detail="Send only one of image_file or image_url",
                    )

                if image_file:
                    image_bytes = image_file.file.read()
                    try:
                        image_data = Image.open(io.BytesIO(image_bytes)).convert('RGBA')
                        image_data = ImageOps.exif_transpose(image_data)
                        image_data.save(image_file_path, "PNG", quality=85, optimize=True)
                    except (UnidentifiedImageError, OSError) as exc:
                        raise HTTPException(status_code=400, detail="Invalid image") from exc
                elif image_url:
                    try:
                        download_file_from_url(image_url, image_file_path)
                    except (UnsafeImageURL, requests.RequestException) as exc:
                        raise HTTPException(
                            status_code=400,
                            detail="Unable to download image",
                        ) from exc
                    image_data = _open_image_file(image_file_path)
                else:
                    if image_required:
                        raise HTTPException(status_code=400, detail="Image Required")

                kwargs[image_url_param_name] = image_url
                if image_file_path_name in kwargs:
                    kwargs[image_file_path_name] = image_file_path
                if image_obj_name in kwargs:
                    kwargs[image_obj_name] = image_data

                result = await func(*args, **kwargs)
                return result
            finally:
                _remove_temp_file(image_file_path)

        return wrapper
    return decorator

def _chat(image_path):
    return ollama.chat(
        model=MODEL_NAME,
        messages=[
            {
                'role': 'user',
                'content': 'Analyze this image and get bank check information in detail.',
                'images': [image_path]
            },
        ],
        format=Check.model_json_schema()
    )


def _raise_model_unavailable(exc):
    raise HTTPException(status_code=503, detail=MODEL_UNAVAILABLE) from exc


async def get_check_data_from_image(image_path):
    try:
        response = await run_in_threadpool(_chat, image_path)
    except ollama.ResponseError as exc:
        if exc.status_code == 404:
            _raise_model_unavailable(exc)
        raise
    except (ollama.RequestError, ConnectionError) as exc:
        _raise_model_unavailable(exc)

    print(response['message'])

    try:
        check_data = Check.model_validate_json(response['message'].content)

        return check_data
    except:
        return None
