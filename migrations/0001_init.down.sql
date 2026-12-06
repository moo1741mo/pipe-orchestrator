-- 0001_init.down.sql
-- Reverses 0001_init.up.sql exactly: every object the up migration creates is
-- removed here, so `pipe db migrate down` returns the database to empty.
DROP TABLE IF EXISTS event_log CASCADE;
DROP TABLE IF EXISTS quota_state CASCADE;
DROP TABLE IF EXISTS stage_model_pin CASCADE;
DROP TABLE IF EXISTS model_registry CASCADE;
DROP TABLE IF EXISTS provider CASCADE;
DROP TABLE IF EXISTS change_request CASCADE;
DROP TABLE IF EXISTS approval CASCADE;
DROP TABLE IF EXISTS defect CASCADE;
DROP TABLE IF EXISTS review CASCADE;
DROP TABLE IF EXISTS waiver CASCADE;
DROP TABLE IF EXISTS finding CASCADE;
DROP TABLE IF EXISTS gate_result CASCADE;
DROP TABLE IF EXISTS gate_def CASCADE;
DROP TABLE IF EXISTS bundle CASCADE;
DROP TABLE IF EXISTS artifact_edge CASCADE;
DROP TABLE IF EXISTS artifact_version CASCADE;
DROP TABLE IF EXISTS artifact CASCADE;
DROP TABLE IF EXISTS attempt CASCADE;
DROP TABLE IF EXISTS stage CASCADE;
DROP TABLE IF EXISTS stage_def CASCADE;
DROP TABLE IF EXISTS project CASCADE;
DROP TABLE IF EXISTS waitlist_request CASCADE;
DROP TABLE IF EXISTS pack_pair CASCADE;
DROP TABLE IF EXISTS pack CASCADE;

DROP FUNCTION IF EXISTS forbid_event_mutation() CASCADE;
DROP FUNCTION IF EXISTS check_approval_bundle() CASCADE;
DROP FUNCTION IF EXISTS forbid_data_class_change() CASCADE;
DROP FUNCTION IF EXISTS forbid_artifact_version_delete() CASCADE;
DROP FUNCTION IF EXISTS forbid_artifact_content_change() CASCADE;
DROP FUNCTION IF EXISTS check_critic_family() CASCADE;
DROP FUNCTION IF EXISTS check_attempt_data_class() CASCADE;

DROP TYPE IF EXISTS circuit_state;
DROP TYPE IF EXISTS quota_window;
DROP TYPE IF EXISTS model_role;
DROP TYPE IF EXISTS cr_decision;
DROP TYPE IF EXISTS approval_decision;
DROP TYPE IF EXISTS approval_role;
DROP TYPE IF EXISTS defect_state;
DROP TYPE IF EXISTS review_verdict;
DROP TYPE IF EXISTS reviewer_kind;
DROP TYPE IF EXISTS finding_state;
DROP TYPE IF EXISTS severity;
DROP TYPE IF EXISTS gate_status;
DROP TYPE IF EXISTS artifact_version_status;
DROP TYPE IF EXISTS attempt_status;
DROP TYPE IF EXISTS attempt_kind;
DROP TYPE IF EXISTS stage_state;
DROP TYPE IF EXISTS data_class;
DROP TYPE IF EXISTS pack_status;
DROP TYPE IF EXISTS pack_kind;
