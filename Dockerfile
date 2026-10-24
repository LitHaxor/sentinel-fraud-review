FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/srv/src:/srv \
    MODEL_CACHE_DIR=/models \
    HF_HOME=/tmp/huggingface

WORKDIR /srv

RUN pip install --no-cache-dir uv==0.7.21

# CPU-only torch first, then the rest, so the image stays small and needs no GPU.
COPY requirements/app.txt requirements/app.txt
RUN uv pip install --system --no-cache torch==2.16.0 --index-url https://download.pytorch.org/whl/cpu \
 && uv pip install --system --no-cache -r requirements/app.txt

COPY src ./src
COPY apps ./apps

RUN useradd --uid 10001 --create-home app \
 && mkdir -p /models \
 && chown app /models
USER app

EXPOSE 8080
CMD ["uvicorn", "apps.main:app", "--host", "0.0.0.0", "--port", "8080"]
