FROM python:3.15-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    CAST_DATA_DIR=/data \
    CAST_MEDIA_DIR=/tmp/cast-media

RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg tzdata ca-certificates \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --create-home --uid 1000 --shell /usr/sbin/nologin cast \
 && mkdir -p /data /tmp/cast-media \
 && chown -R cast:cast /data /tmp/cast-media

WORKDIR /app
COPY pyproject.toml README.md ./
COPY cast_app ./cast_app
RUN pip install --no-cache-dir . \
 && chown -R cast:cast /app

USER cast
EXPOSE 8080

HEALTHCHECK --interval=60s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=4).status == 200 else 1)"

CMD ["uvicorn", "cast_app.main:app", "--host", "0.0.0.0", "--port", "8080", "--no-server-header"]
