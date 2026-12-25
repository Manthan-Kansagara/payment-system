FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev
COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app
COPY scripts ./scripts
RUN useradd --system app
USER app
EXPOSE 8100
HEALTHCHECK --interval=5s --timeout=3s --retries=20 CMD [".venv/bin/python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8100/api/health', timeout=2)"]
# Only nginx can reach this container, so its X-Forwarded-For header can be trusted.
CMD ["sh", "-c", ".venv/bin/alembic upgrade head && .venv/bin/python -m scripts.seed && exec .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8100 --proxy-headers --forwarded-allow-ips '*'"]
