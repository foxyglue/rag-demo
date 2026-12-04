FROM ghcr.io/astral-sh/uv:0.13.0 AS uv
FROM python:3.12-slim
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr tesseract-ocr-eng tesseract-ocr-ind libgomp1 \
    && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --group ingestion --no-install-project && uv cache clean
COPY scripts/prepare_docling.py ./scripts/prepare_docling.py
RUN uv run --no-sync python -m scripts.prepare_docling \
    && mkdir -p /app/data /app/.cache/tmp \
    && chown -R 10001:10001 /app/data /app/.cache
COPY shared ./shared
COPY worker ./worker
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
ENV HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_HOME=/app/.cache/huggingface TMPDIR=/app/.cache/tmp
USER 10001:10001
EXPOSE 8001
CMD ["uvicorn", "worker.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8001"]
