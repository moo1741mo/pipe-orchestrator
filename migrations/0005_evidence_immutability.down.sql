DROP TRIGGER IF EXISTS defect_identity ON defect;
DROP FUNCTION IF EXISTS keep_defect_identity();
DROP TRIGGER IF EXISTS review_immutable ON review;
DROP FUNCTION IF EXISTS forbid_review_change();
DROP TRIGGER IF EXISTS finding_immutable ON finding;
DROP FUNCTION IF EXISTS forbid_finding_change();
DROP TRIGGER IF EXISTS gate_result_immutable ON gate_result;
DROP FUNCTION IF EXISTS forbid_gate_result_change();
ALTER TABLE review DROP CONSTRAINT IF EXISTS review_stage_round_unique;
