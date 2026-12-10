-- Refuse to go back while a verdict or an automated approval is on record: dropping the table
-- would erase the evidence an approval cited, and removing the role would leave approvals that
-- name a role the enum no longer has.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM reviewer_verdict) THEN
        RAISE EXCEPTION 'reviewer_verdict holds rows; this round cannot be undone without losing them';
    END IF;
    IF EXISTS (SELECT 1 FROM approval WHERE role = 'automated_reviewer') THEN
        RAISE EXCEPTION 'an approval in the automated_reviewer role is on record; it cannot be undone here';
    END IF;
END
$$;

DROP TRIGGER IF EXISTS reviewer_verdict_no_update_delete ON reviewer_verdict;
DROP FUNCTION IF EXISTS reviewer_verdict_is_append_only();
DROP TABLE IF EXISTS reviewer_verdict;

ALTER TYPE approval_role RENAME TO approval_role_without_automated;
CREATE TYPE approval_role AS ENUM ('client', 'owner', 'human_reviewer');
ALTER TABLE approval ALTER COLUMN role TYPE approval_role USING role::text::approval_role;
ALTER TABLE stage_def ALTER COLUMN approval_role TYPE approval_role
    USING approval_role::text::approval_role;
DROP TYPE approval_role_without_automated;
