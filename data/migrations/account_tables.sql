CREATE SEQUENCE IF NOT EXISTS account_employee_id START WITH 10000 MAXVALUE 99999999;

CREATE TABLE IF NOT EXISTS user_accounts (
    email text PRIMARY KEY,
    employee_id text NOT NULL UNIQUE REFERENCES employees,
    salt bytea NOT NULL,
    password_hash bytea NOT NULL
);

CREATE TABLE IF NOT EXISTS login_sessions (
    token_hash bytea PRIMARY KEY,
    employee_id text NOT NULL REFERENCES employees,
    expires_at timestamptz NOT NULL,
    is_demo boolean NOT NULL DEFAULT false
);
CREATE INDEX IF NOT EXISTS login_sessions_expires ON login_sessions (expires_at);

CREATE TABLE IF NOT EXISTS auth_attempts (
    bucket text PRIMARY KEY,
    expires_at timestamptz NOT NULL,
    attempts integer NOT NULL
);
CREATE INDEX IF NOT EXISTS auth_attempts_expires ON auth_attempts (expires_at);

GRANT USAGE ON SCHEMA public TO resolveai_auth;
GRANT USAGE ON SEQUENCE account_employee_id TO resolveai_auth;
GRANT INSERT (employee_id, department, work_location, display_name, joined_on) ON employees TO resolveai_auth;
GRANT SELECT, INSERT ON user_accounts TO resolveai_auth;
GRANT SELECT, INSERT, DELETE ON login_sessions TO resolveai_auth;
GRANT SELECT, INSERT, UPDATE, DELETE ON auth_attempts TO resolveai_auth;
