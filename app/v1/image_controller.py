"""
    API to check image
"""
from typing import Annotated, Optional
from fastapi import APIRouter, File, UploadFile, Form, HTTPException, Query
from helpers.helpers import image_upload_decorator, get_check_data_from_image
from schemas.schemas import Check
router = APIRouter()

@router.post('/check-image',
            tags=["Check"],
            response_model=Check,
            response_description="Check Model",
            responses={
                400: {
                    "description": (
                        "The request has no image, a bad image, "
                        "or a check the model cannot parse."
                    )
                },
                503: {"description": "The llava:7b model is not available."},
            })
@image_upload_decorator(image_required=True)
async def format_check_image_api(
    image_file: UploadFile = File(None, title="Input Check Image"),
    image_url: str = Form(None, title="Check Image URL"),
    image_file_path: Annotated[Optional[str], Query(include_in_schema=False)] = None,
    image_data: Annotated[Optional[object], Query(include_in_schema=False)] = None):
    """Extract check data from an uploaded image or an image URL.

    Args:
        image_file (UploadFile, optional): Check image file.
        image_url (str, optional): Check image URL.
        image_file_path ([type], optional): Internal use only, path of local image file.
        image_data ([type], optional): Internal use only, image data of local image.

    Returns:
        Check: Information from the check image.
    """

    result = await get_check_data_from_image(image_file_path)

    if result:
        return result

    raise HTTPException(status_code=400, detail="Failed to parse check.")
