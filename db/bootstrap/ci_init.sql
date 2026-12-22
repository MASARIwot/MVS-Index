-- CI bootstrap. The GitHub Actions Postgres service starts as a superuser
-- on a throwaway database. This script creates the MVS-Index role and a
-- dummy Yuko database. It is not used in production.

CREATE ROLE mvs_index LOGIN PASSWORD 'mvs_index_ci'
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION;

CREATE DATABASE mvs_index OWNER mvs_index;

CREATE ROLE yuko LOGIN PASSWORD 'yuko_ci'
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION;

CREATE DATABASE yuko OWNER yuko;

REVOKE CONNECT ON DATABASE mvs_index FROM PUBLIC;
REVOKE CONNECT ON DATABASE yuko FROM PUBLIC;
REVOKE CONNECT ON DATABASE postgres FROM PUBLIC;

GRANT CONNECT ON DATABASE mvs_index TO mvs_index;
GRANT CONNECT ON DATABASE yuko TO yuko;

\connect yuko
CREATE TABLE yuko_private (
  id integer PRIMARY KEY,
  note text NOT NULL
);
INSERT INTO yuko_private (id, note) VALUES (1, 'yuko-only');
REVOKE ALL ON TABLE yuko_private FROM PUBLIC;
GRANT ALL ON TABLE yuko_private TO yuko;
