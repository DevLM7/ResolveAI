\set ON_ERROR_STOP on
\getenv auth_password AUTH_DB_PASSWORD
BEGIN;

SELECT 'CREATE ROLE resolveai_auth LOGIN' WHERE NOT EXISTS (
    SELECT FROM pg_roles WHERE rolname = 'resolveai_auth'
) \gexec
ALTER ROLE resolveai_auth PASSWORD :'auth_password';
\ir account_tables.sql
COMMIT;
