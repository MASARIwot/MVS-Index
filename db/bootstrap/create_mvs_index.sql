-- One-time create step for the shared Postgres server.
-- Run as a superuser. Replace the password before running.
-- This does not touch Yuko tables.

CREATE ROLE mvs_index LOGIN PASSWORD 'replace-me'
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION;

CREATE DATABASE mvs_index OWNER mvs_index;

REVOKE CONNECT ON DATABASE mvs_index FROM PUBLIC;
REVOKE CONNECT ON DATABASE yuko FROM PUBLIC;

GRANT CONNECT ON DATABASE mvs_index TO mvs_index;
GRANT CONNECT ON DATABASE yuko TO yuko;
