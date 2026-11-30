FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DISCOVERY_FILE=/data/lan.json \
    SCAN_MINUTES=5

WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
RUN pip install .

CMD ["python", "-m", "tuya_discovery"]
