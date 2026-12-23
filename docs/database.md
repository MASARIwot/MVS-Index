# Database and shared Postgres

MVS-Index uses the Postgres server that already runs Yuko. It does not start a second Postgres process in production.

The app connects as its own role to its own database. It has no grants on Yuko tables.

Anime poster files live on the filesystem in `POSTER_DIR`. Each title row keeps the public poster link in `titles.poster_path`. The image bytes are not stored in Postgres.

## One-time create step

Run this once as a Postgres superuser, against the existing server. Do not put this in an application migration. Replace the password. Do not log it.

```sql
CREATE ROLE mvs_index LOGIN PASSWORD 'replace-me'
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION;

CREATE DATABASE mvs_index OWNER mvs_index;

REVOKE CONNECT ON DATABASE mvs_index FROM PUBLIC;
REVOKE CONNECT ON DATABASE yuko FROM PUBLIC;

GRANT CONNECT ON DATABASE mvs_index TO mvs_index;
GRANT CONNECT ON DATABASE yuko TO yuko;
```

`yuko` is the existing Yuko database and role name on the test host. Confirm those names on the server before running the `REVOKE` and the Yuko `GRANT`. This step does not create, alter, or read Yuko tables.

Then apply schema migrations as `mvs_index`:

```bash
DATABASE_URL=postgresql://mvs_index:...@postgres:5432/mvs_index \
  python -m mvs_index.db.migrate
```

## Network

Create the external Docker network once. Attach Yuko's Postgres, `api`, `worker`, and later Yuko. Postgres stays unpublished on the host.

```bash
docker network create mvs-shared
```

Connecting Postgres to that network is a manual step. A Yuko deploy recreates only the bot container. An MVS-Index deploy recreates only `api`, `worker`, and `nginx`. Neither deploy reconnects Docker networks.

## Pool and memory

The app pool is 3 connections plus 2 overflow. Each MVS-Index service has a `mem_limit` so a collector spike cannot take the shared Postgres down with it.

## Local and tests

Development and CI may start Postgres 16. That process is not part of the production Compose file. The local init script creates the `mvs_index` database and role, plus a dummy `yuko` database so tests can prove isolation.
