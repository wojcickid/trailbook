FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TRAILBOOK_DATA_DIR=/data

WORKDIR /app
COPY pyproject.toml README.md LICENSE CHANGELOG.md ./
COPY trailbook ./trailbook
RUN pip install --no-cache-dir ".[garmin]" \
    && useradd --system --uid 10001 --no-create-home trailbook \
    && mkdir -p /data && chown trailbook /data

USER trailbook
VOLUME /data
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=3)"
CMD ["python", "-m", "trailbook"]
