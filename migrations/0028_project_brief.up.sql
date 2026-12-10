-- The words a stage is told to build to are an input, not a column of the catalog.
--
-- The catalog row for a stage is owner-only, so a brief written there is refused at seed time and
-- the database keeps the old text. That happened: a design run was spent on a brief that never
-- reached the model. A brief is therefore a versioned row per project, stored by hash, and the
-- stage refuses to author without one. Rows are append-only, so a re-run with different words is a
-- new version with a different hash and the earlier text stays on record.
CREATE TABLE project_brief (
    id uuid PRIMARY KEY,
    project_id uuid NOT NULL REFERENCES project(id) ON DELETE CASCADE,
    name text NOT NULL CHECK (name IN ('intake', 'design')),
    version_no int NOT NULL CHECK (version_no >= 1),
    content_hash text NOT NULL,
    storage_ref text NOT NULL,
    created_by text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (project_id, name, version_no)
);

CREATE FUNCTION project_brief_is_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'project_brief rows are append-only: register a new version instead';
END;
$$;

CREATE TRIGGER project_brief_no_update_delete
    BEFORE UPDATE OR DELETE ON project_brief
    FOR EACH ROW EXECUTE FUNCTION project_brief_is_append_only();
