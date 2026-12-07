# syntax=docker/dockerfile:1
FROM python:3.12.7-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HUB_DISABLE_XET=1 \
    PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True \
    FLAGS_use_mkldnn=0 \
    PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT=0 \
    PADDLE_PDX_CACHE_HOME=/opt/paddlex \
    PHARMA_OCR_DATA_DIR=/data \
    PHARMA_OCR_WARMUP_ON_STARTUP=true \
    PHARMA_OCR_LOG_LEVEL=INFO

# System libraries required by OpenCV, PaddlePaddle CPU, and PDFium
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    libgl1 \
    libglib2.0-0 \
    libgomp1 \
    libsm6 \
    libxext6 \
    libxrender1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt ./requirements.txt
RUN pip install --upgrade pip && pip install -r requirements.txt

# Preload English PaddleOCR models into /opt/paddlex so production cold starts do not depend on runtime downloads
ARG PRELOAD_OCR_MODELS=true
RUN if [ "$PRELOAD_OCR_MODELS" = "true" ]; then \
      python -c "from paddleocr import PaddleOCR; PaddleOCR(lang='en', enable_mkldnn=False, use_doc_orientation_classify=True, use_doc_unwarping=False, use_textline_orientation=True)"; \
    fi

COPY app ./app
COPY tests/artifacts ./tests/artifacts

RUN mkdir -p /data/uploads /data/processed /data/backups /data/real_eval /opt/paddlex

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8000\")}/api/health', timeout=5)"

# Single worker is mandatory for thread-safe PaddleOCR singleton, SQLite WAL, and sequential bulk queue
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --proxy-headers --forwarded-allow-ips='*'"]
