# Use a Miniconda base image
FROM continuumio/miniconda3:latest

# Accept Anaconda channel Terms of Service so `conda create` can run
# in a non-interactive build. See https://www.anaconda.com/docs/getting-started/tos-plugin
ENV CONDA_PLUGINS_AUTO_ACCEPT_TOS=true

# Set the working directory inside the container
WORKDIR /app

# ImageMagick / MagickWand is required by check_imaging.py (X9 TIFF helper).
# curl is required to install Ollama.
RUN apt-get update && apt-get install -y --no-install-recommends \
        curl \
        imagemagick \
        libmagickwand-dev \
    && rm -rf /var/lib/apt/lists/*

# Create a new Conda environment for your application
RUN conda create -n check-image python=3.13 -y
# Put the environment on PATH so later RUN steps and CMD find uvicorn
ENV PATH="/opt/conda/envs/check-image/bin:$PATH"

# Copy requirements.txt and install Python dependencies using pip
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Install Ollama (using the official script for Linux)
# This assumes you want Ollama server running within this container
# The container does not include the llava:7b model. Pull it after start:
#   docker exec <container> ollama pull llava:7b
RUN curl -fsSL https://ollama.com/install.sh | sh

# Copy your application code
COPY . .

# Expose the port Uvicorn will listen on (e.g., 8000)
EXPOSE 8000

# Command to run your application with Uvicorn
# Replace 'main:app' with your actual FastAPI application entry point
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
