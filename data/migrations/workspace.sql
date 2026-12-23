BEGIN;

ALTER TABLE employees
    ADD COLUMN IF NOT EXISTS display_name text,
    ADD COLUMN IF NOT EXISTS job_title text,
    ADD COLUMN IF NOT EXISTS manager text,
    ADD COLUMN IF NOT EXISTS joined_on date;

UPDATE employees
SET display_name = 'Jordan Mehta', job_title = 'Product Analyst',
    manager = 'Kiran Rao', joined_on = DATE '2023-06-12'
WHERE employee_id = 'E102' AND display_name IS NULL;

ALTER TABLE support_tickets ADD COLUMN IF NOT EXISTS priority text NOT NULL DEFAULT 'medium'
    CHECK (priority IN ('low', 'medium', 'high'));
ALTER TABLE support_tickets ADD COLUMN IF NOT EXISTS topic text NOT NULL DEFAULT 'General'
    CHECK (topic IN ('General', 'Hardware', 'Network', 'Software', 'Accounts'));
ALTER TABLE support_tickets DROP CONSTRAINT IF EXISTS support_tickets_status_check;
ALTER TABLE support_tickets ADD CONSTRAINT support_tickets_status_check
    CHECK (status IN ('open', 'in_progress', 'closed'));

CREATE TABLE IF NOT EXISTS employee_assets (
    asset_tag text PRIMARY KEY,
    employee_id text NOT NULL REFERENCES employees,
    name text NOT NULL,
    device_type text NOT NULL,
    assigned_on date NOT NULL
);

CREATE TABLE IF NOT EXISTS leave_history (
    employee_id text NOT NULL REFERENCES employees,
    leave_type text NOT NULL CHECK (leave_type IN ('annual', 'sick', 'casual')),
    start_on date NOT NULL,
    days numeric(5,1) NOT NULL CHECK (days > 0),
    status text NOT NULL CHECK (status IN ('approved', 'pending', 'declined')),
    PRIMARY KEY (employee_id, leave_type, start_on)
);

INSERT INTO employee_assets VALUES
    ('LH-LT-041', 'E102', 'Lenovo ThinkPad T14', 'Laptop', '2026-01-12'),
    ('LH-MN-087', 'E102', 'LG UltraFine 27', 'Monitor', '2026-01-12')
ON CONFLICT DO NOTHING;

INSERT INTO leave_history VALUES
    ('E102', 'annual', '2026-09-14', 6, 'approved'),
    ('E102', 'sick', '2026-06-08', 3, 'approved'),
    ('E102', 'casual', '2026-03-12', 2, 'approved')
ON CONFLICT DO NOTHING;

INSERT INTO support_tickets (ticket_id, employee_id, category, subject, description, status, priority, created_at)
VALUES
    ('66d0b414-4184-4ecb-8de1-04083a100001', 'E102', 'IT', 'VPN disconnects after sign-in',
     'Intermittent connection drops on a managed laptop.', 'in_progress', 'medium', '2026-12-16T09:00:00Z'),
    ('66d0b414-4184-4ecb-8de1-04083a100002', 'E102', 'IT', 'Access to design software',
     'Access request approved and completed.', 'closed', 'low', '2026-11-27T12:30:00Z')
ON CONFLICT DO NOTHING;
UPDATE support_tickets SET topic = 'Network' WHERE ticket_id = '66d0b414-4184-4ecb-8de1-04083a100001';
UPDATE support_tickets SET topic = 'Software' WHERE ticket_id = '66d0b414-4184-4ecb-8de1-04083a100002';

GRANT SELECT (display_name, job_title, manager, joined_on) ON employees TO resolveai_mcp;
GRANT SELECT ON employee_assets, leave_history TO resolveai_mcp;
GRANT SELECT (employee_id, subject, priority, topic) ON support_tickets TO resolveai_mcp;
GRANT INSERT (ticket_id, priority, topic) ON support_tickets TO resolveai_mcp;
COMMIT;
