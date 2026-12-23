\set ON_ERROR_STOP on
\getenv policy_password POLICY_DB_PASSWORD
\getenv mcp_password MCP_DB_PASSWORD

BEGIN;
CREATE EXTENSION IF NOT EXISTS vector;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;

SELECT 'CREATE ROLE resolveai_policy LOGIN' WHERE NOT EXISTS (
    SELECT FROM pg_roles WHERE rolname = 'resolveai_policy'
) \gexec
SELECT 'CREATE ROLE resolveai_mcp LOGIN' WHERE NOT EXISTS (
    SELECT FROM pg_roles WHERE rolname = 'resolveai_mcp'
) \gexec
ALTER ROLE resolveai_policy PASSWORD :'policy_password';
ALTER ROLE resolveai_mcp PASSWORD :'mcp_password';

CREATE TABLE IF NOT EXISTS employees (
    employee_id text PRIMARY KEY CHECK (employee_id ~ '^E[0-9]{3,8}$'),
    department text NOT NULL,
    work_location text NOT NULL
);
CREATE TABLE IF NOT EXISTS leave_balances (
    employee_id text REFERENCES employees,
    leave_type text CHECK (leave_type IN ('annual', 'sick', 'casual')),
    entitlement numeric(5,1) NOT NULL CHECK (entitlement >= 0),
    used numeric(5,1) NOT NULL CHECK (used BETWEEN 0 AND entitlement),
    PRIMARY KEY (employee_id, leave_type)
);
CREATE TABLE IF NOT EXISTS support_tickets (
    ticket_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    employee_id text NOT NULL REFERENCES employees,
    category text NOT NULL CHECK (category IN ('HR', 'IT')),
    subject text NOT NULL CHECK (char_length(subject) BETWEEN 1 AND 100),
    description text NOT NULL CHECK (char_length(description) BETWEEN 1 AND 2000),
    status text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'closed')),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS policy_chunks (
    index_key text NOT NULL,
    chunk_id text NOT NULL,
    title text NOT NULL,
    section text NOT NULL,
    source text NOT NULL,
    body text NOT NULL,
    embedding vector NOT NULL,
    PRIMARY KEY (index_key, chunk_id)
);

INSERT INTO employees VALUES
    ('E101', 'Operations', 'Bengaluru'),
    ('E102', 'Product', 'Mumbai'),
    ('E103', 'Finance', 'Pune')
ON CONFLICT DO NOTHING;

INSERT INTO leave_balances VALUES
    ('E101', 'annual', 18, 9), ('E101', 'sick', 10, 2), ('E101', 'casual', 6, 3),
    ('E102', 'annual', 18, 6), ('E102', 'sick', 10, 3), ('E102', 'casual', 6, 2),
    ('E103', 'annual', 18, 4.5), ('E103', 'sick', 10, 5), ('E103', 'casual', 6, 1)
ON CONFLICT DO NOTHING;

GRANT USAGE ON SCHEMA public TO resolveai_policy, resolveai_mcp;
GRANT SELECT, INSERT ON policy_chunks TO resolveai_policy;
GRANT SELECT (employee_id, department, work_location) ON employees TO resolveai_mcp;
GRANT SELECT (employee_id, leave_type, entitlement, used) ON leave_balances TO resolveai_mcp;
GRANT INSERT (employee_id, category, subject, description) ON support_tickets TO resolveai_mcp;
GRANT SELECT (ticket_id, category, status, created_at) ON support_tickets TO resolveai_mcp;
COMMIT;

\ir migrations/workspace.sql
\ir migrations/accounts.sql
