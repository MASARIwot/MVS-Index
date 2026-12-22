# MVS-Index

MVS-Index links anime and game titles to company stocks. This repository is the rewrite of the earlier anime-stock dashboard.

The walking skeleton starts nginx, the FastAPI `api`, and the `worker`. Production uses the existing Postgres server with a separate database and a non-superuser role. A local Postgres 16 is only for development and tests.

## What starts

| Process | Role |
|---|---|
| `nginx` | Serves the public static site and proxies `/api/` to FastAPI. Admin is bound to `127.0.0.1` only. |
| `api` | Reads stored data and accepts admin login. Does not collect prices or call a model. |
| `worker` | Runs stub collectors and analysis jobs on a loop, then stores a heartbeat. |

Postgres is not a second production process. See [docs/database.md](docs/database.md) for the one-time database and role create step.

Admin login, cookie flags, CSRF, and the rate limit are described in [docs/admin.md](docs/admin.md). Until DNS and HTTPS exist, open admin only through an SSH tunnel. The public IP serves the public site and the public API.

## Local run

```bash
cp .env.example .env
mkdir -p secrets
python -m mvs_index.admin.hash_password > secrets/admin_password_hash
chmod 644 secrets/admin_password_hash
# Fill DATABASE_URL, SESSION_SECRET, ADMIN_GATEWAY_TOKEN
docker compose -f docker-compose.yml -f docker-compose.local.yml up --build
```

- Public site: http://127.0.0.1:8088
- Admin (loopback): http://127.0.0.1:8080
- API health: http://127.0.0.1:8088/healthz

Generate the admin hash:

```bash
python -m mvs_index.admin.hash_password
```

## Tests

Unit tests do not need the network. Integration tests need Postgres 16.

```bash
python -m pip install -e ".[dev]"
pytest -q
```

CI runs the same tests against Postgres 16.

## Layout

- `src/mvs_index/collection` — collector interfaces and stubs
- `src/mvs_index/analysis` — index, FX by date, trading day, demo trend
- `src/mvs_index/api` — FastAPI public and admin HTTP
- `src/mvs_index/site` — static public and admin pages
- `src/mvs_index/worker` — scheduler loop
- `src/mvs_index/db` — models, pool, migrations

Secrets stay in the environment. They are not stored in this repository.
