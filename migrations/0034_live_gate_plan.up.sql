-- An attempt may acquire one live gate plan. It cannot resume with different inputs or versions.
CREATE TABLE attempt_gate_plan (
    attempt_id uuid PRIMARY KEY REFERENCES attempt(id) ON DELETE CASCADE,
    source_tree_hash text NOT NULL,
    plan_hash text NOT NULL,
    plan_json jsonb NOT NULL
);

ALTER TABLE gate_result ADD COLUMN manifest_sha256 text
    CHECK (manifest_sha256 IS NULL OR manifest_sha256 ~ '^[a-f0-9]{64}$');

ALTER TABLE gate_result ADD COLUMN resolved_entrypoint text;
ALTER TABLE gate_result ADD COLUMN runtime_argv jsonb;
