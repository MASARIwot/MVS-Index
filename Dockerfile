FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin mvs \
    && mkdir -p /var/lib/mvs-index/posters \
    && chown -R mvs:mvs /var/lib/mvs-index

# Dependencies get their own layer so source changes reuse it.
COPY pyproject.toml /app/
RUN python -c "import tomllib; p = tomllib.load(open('pyproject.toml', 'rb')); \
print('\\n'.join(p['build-system']['requires'] + p['project']['dependencies']))" \
    > /tmp/requirements.txt \
    && pip install --no-cache-dir -r /tmp/requirements.txt

COPY README.md alembic.ini /app/
COPY alembic /app/alembic
COPY src /app/src

RUN pip install --no-cache-dir --no-deps --no-build-isolation .

USER mvs

EXPOSE 8000

CMD ["python", "-m", "mvs_index.api"]
