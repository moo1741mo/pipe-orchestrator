-- Refuse to go back while any brief is on record: dropping the table would erase the words a
-- stage was told to build to, and a down migration that silently erased evidence is worse than one
-- that stops.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM project_brief) THEN
        RAISE EXCEPTION 'project_brief holds rows; this round cannot be undone without losing them';
    END IF;
END
$$;

DROP TRIGGER IF EXISTS project_brief_no_update_delete ON project_brief;
DROP FUNCTION IF EXISTS project_brief_is_append_only();
DROP TABLE IF EXISTS project_brief;
