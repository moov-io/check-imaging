import os
import subprocess
import json
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi
from app.v1.image_controller import router as image_router
from core.config import TEMP_DIR_PATH


@asynccontextmanager
async def lifespan(app: FastAPI):
    os.makedirs(TEMP_DIR_PATH, mode=0o755, exist_ok=True)

    # When OLLAMA_HOST is set, use that server and do not start ollama serve.
    ollama_process = None
    ollama_host = os.environ.get("OLLAMA_HOST", "").strip()
    if ollama_host:
        print(f"Using Ollama at {ollama_host}.")
    else:
        print("Starting Ollama server...")
        try:
            ollama_process = subprocess.Popen(["ollama", "serve"])
            print("Ollama server started.")
        except FileNotFoundError:
            print(
                "Ollama binary not found. Install Ollama and pull llava:7b, "
                "or POST /check-image returns 503."
            )
        except OSError as exc:
            print(f"Unable to start Ollama server: {exc}")

    yield
    if ollama_process is not None:
        print("Stopping Ollama server...")
        ollama_process.terminate() # or ollama_process.kill() if terminate isn't enough
        ollama_process.wait() # Wait for the process to terminate
        print("Ollama server stopped.")


# Create the FastAPI app instance
app = FastAPI(lifespan=lifespan)

app.include_router(image_router)

@app.exception_handler(HTTPException)
async def http_exception_handler(request, exc):
    if isinstance(exc.detail, str):
        return JSONResponse(status_code=exc.status_code, content={ 'message': exc.detail })
    return JSONResponse(status_code=exc.status_code, content=exc.detail)

@app.exception_handler(Exception)
async def generic_exception_handler(request, exc):
    return JSONResponse(status_code=500, content={"message": "Internal Server Error"})

# Cross-origin access is off unless CORS_ALLOW_ORIGINS is set to a
# comma-separated list of origins. "*" cannot be used with credentials.
_cors_origins = [
    origin.strip()
    for origin in os.environ.get("CORS_ALLOW_ORIGINS", "").split(",")
    if origin.strip()
]
if _cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_cors_origins,
        allow_credentials="*" not in _cors_origins,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["*"],
    )

@app.get('/health', tags=["Other"])
def health():
    '''
        Check API health status.
    '''
    return {"status": "OK"}


def custom_openapi():
    '''
        Define custom openapi.
    '''
    if app.openapi_schema:
        return app.openapi_schema
    openapi_schema = get_openapi(
        title='Moov Check Imaging API',
        version='1.0.0',
        description=(
            "Extract data from a check image with a local Ollama llava:7b model."
        ),
        servers=[{'url': 'http://localhost:8000' }],
        routes=app.routes,
    )
    openapi_schema["info"]["x-logo"] = {
        "url": "https://moov.io/favicon.png"
    }
    app.openapi_schema = openapi_schema
    return app.openapi_schema


app.openapi = custom_openapi

def generate_openapi():
    with open("openapi.json", "w") as f:
        jsonContent = app.openapi()
        json.dump(jsonContent, f, indent=2)

if __name__ == "__main__":
    generate_openapi()
