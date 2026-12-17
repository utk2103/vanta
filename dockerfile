FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/* \
    && useradd -m app

COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv

WORKDIR /app
# app/db/migrate.py locates alembic/ relative to the source tree, so keep the
# source layout and install editable (uv sync does) instead of building a wheel.
COPY pyproject.toml uv.lock LICENSE alembic.ini ./
COPY alembic ./alembic
COPY app ./app
COPY vanta ./vanta
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    PATH=/app/.venv/bin:$PATH
RUN uv sync --frozen --no-default-groups --extra capture --extra postgres \
    && playwright install --with-deps chromium \
    && rm -rf /var/lib/apt/lists/* \
    && chmod -R a+rX /ms-playwright \
    && mkdir /data \
    && chown app:app /data /app

ENV VANTA_DATA_DIR=/data \
    VANTA_DATABASE_URL=sqlite:////data/vanta.db
VOLUME /data
EXPOSE 8000
USER app
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
