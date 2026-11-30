import io
import os
from typing import Callable
from functools import wraps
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


def download_file_from_url(url, output_path):
    '''
        Download file from URL
    '''
    response = requests.get(url, stream=True, timeout=10)
    response.raise_for_status()
    with open(output_path, 'wb') as file:
        file.write(response.content)
    print(f"File downloaded as {output_path}")
    return True


def url_to_image(url:str) -> Image.Image:
    if not url:
        return None

    try:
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
                except requests.RequestException as exc:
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
