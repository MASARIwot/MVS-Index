FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin mvs \
    && mkdir -p /var/lib/mvs-index/posters \
    && chown -R mvs:mvs /var/lib/mvs-index

COPY pyproject.toml README.md /app/
COPY src /app/src
COPY alembic.ini /app/alembic.ini
COPY alembic /app/alembic

RUN pip install --no-cache-dir .

USER mvs

EXPOSE 8000

CMD ["python", "-m", "mvs_index.api"]
