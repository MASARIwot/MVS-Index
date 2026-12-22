-- Local and CI only. Creates a dummy Yuko database so isolation can be tested.
-- Production uses docs/database.md on the existing Postgres server.

CREATE ROLE mvs_index LOGIN PASSWORD 'mvs_index_local'
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION;

CREATE DATABASE mvs_index OWNER mvs_index;

CREATE ROLE yuko LOGIN PASSWORD 'yuko_local'
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION;

CREATE DATABASE yuko OWNER yuko;

REVOKE CONNECT ON DATABASE mvs_index FROM PUBLIC;
REVOKE CONNECT ON DATABASE yuko FROM PUBLIC;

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
