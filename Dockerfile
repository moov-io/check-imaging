FROM python:3.14

# Set the working directory inside the container
WORKDIR /app

# ImageMagick / MagickWand is required by check_imaging.py (X9 TIFF helper).
# curl is required to install Ollama.
# zstd is required by the Ollama install script to extract its archive.
RUN apt-get update && apt-get install -y --no-install-recommends \
        curl \
        imagemagick \
        libmagickwand-dev \
        zstd \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements.txt and install Python dependencies using pip
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Install Ollama (using the official script for Linux)
# This assumes you want Ollama server running within this container
# The container does not include the llava:7b model. Pull it after start:
#   docker exec <container> ollama pull llava:7b
# To use an Ollama server outside the container, set OLLAMA_HOST.
RUN curl -fsSL https://ollama.com/install.sh | sh

# Copy your application code
COPY . .

# Expose the port Uvicorn will listen on (e.g., 8000)
EXPOSE 8000

# Command to run your application with Uvicorn
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
