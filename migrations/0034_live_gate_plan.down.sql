ALTER TABLE gate_result DROP COLUMN runtime_argv, DROP COLUMN resolved_entrypoint;
ALTER TABLE gate_result DROP COLUMN manifest_sha256;
DROP TABLE attempt_gate_plan;
