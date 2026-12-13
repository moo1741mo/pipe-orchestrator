DROP TRIGGER live_gate_provenance_immutable ON gate_result;
DROP FUNCTION forbid_live_gate_provenance_change();
DROP TRIGGER live_gate_plan_immutable ON attempt_gate_plan;
DROP FUNCTION forbid_live_gate_plan_change();
ALTER TABLE gate_result DROP COLUMN runtime_argv, DROP COLUMN resolved_entrypoint;
ALTER TABLE gate_result DROP COLUMN manifest_sha256;
DROP TABLE attempt_gate_plan;
