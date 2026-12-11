-- Run ONLY for the synthetic ReportHub project, after migration 0001.
-- psql variables developer_sub and employee_sub must be real subjects from /api/v1/me.
-- No password, token or document content is stored by this script.
\set ON_ERROR_STOP on
BEGIN;
CREATE TEMP TABLE demo_subjects (role_id text PRIMARY KEY, subject text UNIQUE NOT NULL CHECK (subject <> '')) ON COMMIT DROP;
INSERT INTO demo_subjects VALUES ('developer', :'developer_sub'), ('employee', :'employee_sub');
INSERT INTO roles(role_id,name) VALUES ('developer','Developer'),('employee','Employee') ON CONFLICT (role_id) DO NOTHING;
INSERT INTO projects(project_id,name) VALUES ('reporthub','ReportHub') ON CONFLICT (project_id) DO NOTHING;
INSERT INTO users(issuer,subject) SELECT 'http://localhost:8080/realms/devknowledge',subject FROM demo_subjects ON CONFLICT (issuer,subject) DO NOTHING;
INSERT INTO project_members(project_id,user_id)
SELECT 'reporthub',u.user_id FROM users u JOIN demo_subjects s ON s.subject=u.subject WHERE u.issuer='http://localhost:8080/realms/devknowledge' AND u.is_active
ON CONFLICT DO NOTHING;
-- Seed new memberships without reviving disabled users or overwriting existing roles.
INSERT INTO project_member_roles(project_id,user_id,role_id)
SELECT pm.project_id,pm.user_id,s.role_id FROM project_members pm JOIN users u ON u.user_id=pm.user_id
JOIN demo_subjects s ON s.subject=u.subject WHERE pm.project_id='reporthub' AND u.issuer='http://localhost:8080/realms/devknowledge' AND u.is_active
ON CONFLICT DO NOTHING;
COMMIT;
