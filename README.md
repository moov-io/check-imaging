# Check Imaging API

Extract data from a check image with a local Ollama `llava:7b` model. The API returns JSON with the check number, date, amount, payor, payee, bank, memo and MICR fields.

This repository also includes `check_imaging.py`, a Python helper that converts a check image to a black-and-white TIFF for an X9 / Image Cash Letter file. The HTTP API does not call that helper.

## Prerequisites

- Python 3.12, 3.13 or 3.14
- [Ollama](https://ollama.com/). By default the API starts `ollama serve` on the local host. If you set `OLLAMA_HOST`, the API uses that host and does not start `ollama serve`.
- The `llava:7b` model (about 4.7 GB). A GPU is recommended.

Install Ollama and pull the model:

```bash
curl -fsSL https://ollama.com/install.sh | sh
ollama pull llava:7b
```

If the model is not present, `POST /check-image` returns HTTP 503.

## Run locally

From the project root:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --port 8000
```

When `OLLAMA_HOST` is not set, the API starts `ollama serve` as the process starts. If the `ollama` binary is not on `PATH`, the API still starts, and `POST /check-image` returns HTTP 503 until Ollama and `llava:7b` are available.

To use an Ollama server that already runs, set `OLLAMA_HOST` to that address. The API does not start `ollama serve` when `OLLAMA_HOST` is set.

```bash
export OLLAMA_HOST=http://127.0.0.1:11434
uvicorn main:app --port 8000
```

The API is at `http://localhost:8000`. Open `http://localhost:8000/docs` for the interactive schema.

## Installation (Docker)

The image is based on Python 3.14. It installs ImageMagick and MagickWand so that the `check_imaging.py` library can import Wand. The image does not use Conda.

### 1. Build the image

From the project root (where the `Dockerfile` lives):

```bash
docker build -t check-imaging:latest .
```

The image installs Ollama. It does not include the `llava:7b` model.

The image is about 4.4 GB before you download the `llava:7b` model. The container runs as root.

### 2. Run the API

Expose the FastAPI app on port 8000:

```bash
docker run --rm -d --name check-imaging -p 8000:8000 check-imaging:latest
docker exec check-imaging ollama pull llava:7b
```

On a host with a GPU, add `--gpus all` to `docker run`.

To use an Ollama server outside the container, set `OLLAMA_HOST` to that address. The API does not start `ollama serve` in the container when `OLLAMA_HOST` is set:

```bash
docker run --rm -d --name check-imaging -p 8000:8000 \
  -e OLLAMA_HOST=http://192.0.2.10:11434 \
  check-imaging:latest
```

The API is at `http://localhost:8000`. Open `http://localhost:8000/docs` for the schema.

## API Usage

### Endpoint

```
POST /check-image
```

See also the OpenAPI schema at `/docs`.

### How to Send Input

You can either upload a file or provide an image URL via `multipart/form-data`.

-   **Upload a file:** Put the file in the `image_file` form field.
-   **Provide an image URL:** Put the URL string in the `image_url` form field.

> **Important:** Only send one of `image_file` or `image_url` per request.

The handler returns HTTP 400 when the request has no image, both fields, a file that is not an image, or a URL that it cannot download. It returns HTTP 503 when the `llava:7b` model is not available. It returns HTTP 400 with `"Failed to parse check."` when the model output is not valid check data.

The amount, date and MICR values come from the vision model, so the same image can produce a different result on a later request.

### Response

A successful request returns HTTP 200 and a JSON object that matches the `Check` model in `schemas/schemas.py`. Example:

```json
{
  "check_number": "0000",
  "date": "2026-01-01",
  "amount": {
    "numeric": 0.0,
    "written": "Zero and 00/100"
  },
  "payor": {
    "name": "Sample Payor",
    "address": null
  },
  "payee": {
    "name": "Sample Payee",
    "address": null
  },
  "bank": {
    "name": "Sample Bank",
    "code": null
  },
  "memo": null,
  "signature": null,
  "micr": {
    "routing_number": "000000000",
    "account_number": "000000000000",
    "check_number": "0000"
  }
}
```

### Examples

`tests/sample_check_front.jpg` is a synthetic sample image. It is marked SAMPLE / VOID and is not a negotiable instrument.

#### cURL

##### Upload a file

```bash
curl -X POST http://localhost:8000/check-image \
  -F "image_file=@tests/sample_check_front.jpg"
```

This returns JSON with the extracted check fields. The API does not write a TIFF file.

##### Use a remote image URL

The `image_url` value below is a placeholder. Replace it with the URL of an image that the API can reach.

```bash
curl -X POST http://localhost:8000/check-image \
  -F "image_url=https://example.com/path/to/check_front.jpg"
```

#### Python (`requests`)

##### Upload a file

```python
import requests

url = "http://localhost:8000/check-image"
files = {"image_file": open("tests/sample_check_front.jpg", "rb")}
resp = requests.post(url, files=files)
print(resp.status_code)
print(resp.text)
```

##### Use a remote image URL

The `image_url` value below is a placeholder. Replace it with the URL of an image that the API can reach.

```python
import requests

url = "http://localhost:8000/check-image"
data = {
    "image_url": "https://example.com/path/to/check_front.jpg",
}
resp = requests.post(url, data=data)
print(resp.status_code)
print(resp.text)
```

## Security and deployment

Run this service on a private network. Place a reverse proxy in front of the API before you expose port 8000 outside a trusted network. Limit who can reach the service.

The API has no authentication. Anyone who can reach the port can submit images and read the extracted fields. Put an authenticating proxy in front of the service before you expose it.

Temporary upload files are deleted after each request. `image_url` only fetches public HTTP or HTTPS addresses. Browser cross-origin access is off unless you set `CORS_ALLOW_ORIGINS` to a comma-separated list of allowed origins.

## X9 TIFF helper

`check_imaging.format_check_image_for_x9` converts an image to a 240 dpi, Group 4 TIFF that is suitable for an X9 file. This helper is not an HTTP endpoint. It needs ImageMagick / MagickWand on the host. The optional `threshold` argument sets the black-and-white cutoff (`0.0` is all white, `1.0` is all black).

To use the helper on a host, install ImageMagick and the MagickWand library. ImageMagick 7 or later is recommended. ImageMagick 6 has a bug that can make the black-and-white image red.

On Debian or Ubuntu:

```bash
sudo apt-get update
sudo apt-get install -y imagemagick libmagickwand-dev
```

On Debian 12 and Ubuntu 24.04, the `imagemagick` package is ImageMagick 6. On Debian 13 and later releases, it is ImageMagick 7. The Docker image uses Debian and ImageMagick 7.

On macOS, with Homebrew:

```bash
brew install imagemagick
```

Then install the Python dependencies and convert an image:

```bash
pip install -r requirements.txt
```

```python
from check_imaging import format_check_image_for_x9

with open("tests/sample_check_front.jpg", "rb") as in_file:
    converted = format_check_image_for_x9(in_file, threshold=0.67)

with open("check_front.tiff", "wb") as out_file:
    out_file.write(converted.getvalue())
```

`check_imaging.py` also has `create_deposit_ticket_front` and `create_deposit_ticket_back`. These functions make the front and back images of a deposit ticket for an Image Cash Letter file. The HTTP API does not call them. `create_deposit_ticket_front` needs a MICR font that ImageMagick can find under the name `MICR`. If ImageMagick does not list a font named `MICR`, or if ImageMagick raises an error that it cannot read that font (as ImageMagick 6 does), the function raises a `RuntimeError` that names the `MICR` font. This repository does not include a MICR font.
