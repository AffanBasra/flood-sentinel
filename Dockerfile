# Flood Sentinel: one image for every pipeline command.
#   docker build -t flood-sentinel .
#   docker run --rm --env-file .env flood-sentinel weekly
#   docker run --rm --env-file .env -v "$PWD/data:/app/data" flood-sentinel scrape --latest 2
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
RUN useradd --create-home --uid 10001 app && chown -R app /app
USER app

ENTRYPOINT ["python", "main.py"]
CMD ["--help"]
