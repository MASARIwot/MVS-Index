#!/bin/sh
set -eu

# Creates the MVS-Index test database on a local Postgres 16.
# Production uses docs/database.md instead.

ADMIN_URL="${POSTGRES_ADMIN_URL:-postgresql://postgres:postgres@localhost:5432/postgres}"

psql "$ADMIN_URL" -v ON_ERROR_STOP=1 -f db/bootstrap/ci_init.sql
