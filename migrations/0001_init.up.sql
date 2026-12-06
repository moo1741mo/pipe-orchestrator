-- 0001_init.up.sql
-- Orchestrator data model, release 1 (plan section 2.7).
-- Deviations from the plan's pseudo-DDL are marked "-- deviation:".
--   * gate_result.score  -- the review bundle must show score and threshold for
--     scored gates (mutation, coverage, Lighthouse, k6), so the score is stored.
--   * gate_result.bundle_id is nullable: gates run before the review bundle
--     exists and are linked to it when the bundle is created.
--   * stage_def.version is stored on the row (stage definitions are versioned
--     config); stage rows reference the key.
--   * quota_state.window is named window_kind: "window" is a reserved word in
--     Postgres and cannot be a column name without quoting everywhere.
--   * attempt.input_version_ids -- the exact upstream artifact versions the prompt
--     was assembled from, so a bundle is reproducible and invalidation can walk
--     the derived_from edges of one attempt.

CREATE TYPE pack_kind AS ENUM ('frontend', 'backend', 'mobile');
CREATE TYPE pack_status AS ENUM ('coming_soon', 'draft', 'certified', 'available', 'deprecated');
CREATE TYPE data_class AS ENUM ('synthetic', 'public', 'confidential');
CREATE TYPE stage_state AS ENUM (
    'pending', 'ready', 'authoring', 'gating', 'repairing', 'in_review', 'passed',
    'awaiting_approval', 'approved', 'failed', 'escalated', 'human_takeover',
    'rerun_on_higher_tier', 'waiting_capacity', 'invalidated');
CREATE TYPE attempt_kind AS ENUM ('author', 'repair', 'critic');
CREATE TYPE attempt_status AS ENUM ('ok', 'invalid_output', 'provider_error', 'parked');
CREATE TYPE artifact_version_status AS ENUM ('draft', 'submitted', 'approved', 'superseded', 'stale', 'rejected');
CREATE TYPE gate_status AS ENUM ('pass', 'fail', 'error', 'skipped');
CREATE TYPE severity AS ENUM ('blocker', 'major', 'minor', 'info');
CREATE TYPE finding_state AS ENUM ('open', 'fixed', 'waived');
CREATE TYPE reviewer_kind AS ENUM ('critic', 'claude', 'human');
CREATE TYPE review_verdict AS ENUM ('pass', 'fail', 'escalate');
CREATE TYPE defect_state AS ENUM ('open', 'claimed_fixed', 'verified', 'disputed');
CREATE TYPE approval_role AS ENUM ('client', 'owner', 'human_reviewer');
CREATE TYPE approval_decision AS ENUM ('approve', 'reject', 'changes');
CREATE TYPE cr_decision AS ENUM ('open', 'loop_back', 'new_project', 'rejected');
CREATE TYPE model_role AS ENUM ('author', 'critic');
CREATE TYPE quota_window AS ENUM ('minute', 'day');
CREATE TYPE circuit_state AS ENUM ('closed', 'open', 'half_open');

-- Registry -------------------------------------------------------------------
CREATE TABLE pack (
    id text PRIMARY KEY,
    kind pack_kind NOT NULL,
    name text NOT NULL,
    version text NOT NULL,
    status pack_status NOT NULL,
    manifest_hash text NOT NULL,
    certified_at timestamptz,
    manifest_json jsonb NOT NULL DEFAULT '{}'::jsonb
);

CREATE TABLE pack_pair (
    frontend_pack_id text NOT NULL REFERENCES pack(id),
    backend_pack_id text NOT NULL REFERENCES pack(id),
    certified_at timestamptz NOT NULL,
    cert_run_id text NOT NULL,
    PRIMARY KEY (frontend_pack_id, backend_pack_id)
);

CREATE TABLE waitlist_request (
    id uuid PRIMARY KEY,
    project_id uuid,
    kind pack_kind NOT NULL,
    requested_stack text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

-- Projects and stages ---------------------------------------------------------
CREATE TABLE project (
    id uuid PRIMARY KEY,
    name text NOT NULL UNIQUE,
    data_class data_class NOT NULL,
    frontend_pack_id text REFERENCES pack(id),
    backend_pack_id text REFERENCES pack(id),
    mobile_pack_id text REFERENCES pack(id),
    pipeline_version text NOT NULL,
    state text NOT NULL DEFAULT 'active',
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE stage_def (
    key text PRIMARY KEY,
    ord int NOT NULL UNIQUE,
    tier text NOT NULL,
    gate_set text NOT NULL,
    needs_approval boolean NOT NULL,
    approval_role approval_role,
    max_inner_repairs int NOT NULL DEFAULT 3,
    max_outer_rounds int NOT NULL DEFAULT 3,
    title text NOT NULL DEFAULT '',
    version int NOT NULL DEFAULT 1,
    CONSTRAINT stage_def_approval_role_present CHECK (needs_approval = (approval_role IS NOT NULL))
);

CREATE TABLE stage (
    id uuid PRIMARY KEY,
    project_id uuid NOT NULL REFERENCES project(id) ON DELETE CASCADE,
    stage_key text NOT NULL REFERENCES stage_def(key),
    state stage_state NOT NULL DEFAULT 'pending',
    outer_round int NOT NULL DEFAULT 1,
    inner_repairs_used int NOT NULL DEFAULT 0,
    escalation_level int NOT NULL DEFAULT 0,
    opened_at timestamptz,
    closed_at timestamptz,
    UNIQUE (project_id, stage_key)
);

CREATE TABLE attempt (
    id uuid PRIMARY KEY,
    stage_id uuid NOT NULL REFERENCES stage(id) ON DELETE CASCADE,
    outer_round int NOT NULL,
    inner_index int NOT NULL,
    kind attempt_kind NOT NULL,
    tier text NOT NULL,
    provider_id text NOT NULL,
    model_id text NOT NULL,
    prompt_hash text NOT NULL,
    input_bundle_hash text NOT NULL,
    input_version_ids uuid[] NOT NULL DEFAULT '{}',   -- deviation: the exact upstream versions the prompt was built from
    output_version_ids uuid[] NOT NULL DEFAULT '{}',
    tokens_in int NOT NULL DEFAULT 0,
    tokens_out int NOT NULL DEFAULT 0,
    status attempt_status NOT NULL,
    error_class text,
    deviation boolean NOT NULL DEFAULT false,
    idempotency_key text NOT NULL UNIQUE,
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz
);

-- Artifacts -------------------------------------------------------------------
CREATE TABLE artifact (
    id uuid PRIMARY KEY,
    project_id uuid NOT NULL REFERENCES project(id) ON DELETE CASCADE,
    logical_name text NOT NULL,
    kind text NOT NULL,
    UNIQUE (project_id, logical_name)
);

CREATE TABLE artifact_version (
    id uuid PRIMARY KEY,
    artifact_id uuid NOT NULL REFERENCES artifact(id) ON DELETE CASCADE,
    version_no int NOT NULL,
    content_hash text NOT NULL,
    storage_ref text NOT NULL,
    parent_version_id uuid REFERENCES artifact_version(id),
    produced_by_attempt_id uuid REFERENCES attempt(id),
    status artifact_version_status NOT NULL DEFAULT 'draft',
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (artifact_id, version_no)
);

-- derived_from: from_version is upstream, to_version is downstream.
CREATE TABLE artifact_edge (
    from_version_id uuid NOT NULL REFERENCES artifact_version(id) ON DELETE CASCADE,
    to_version_id uuid NOT NULL REFERENCES artifact_version(id) ON DELETE CASCADE,
    PRIMARY KEY (from_version_id, to_version_id),
    CONSTRAINT artifact_edge_no_self_loop CHECK (from_version_id <> to_version_id)
);

CREATE TABLE bundle (
    id uuid PRIMARY KEY,
    stage_id uuid NOT NULL REFERENCES stage(id) ON DELETE CASCADE,
    version_ids uuid[] NOT NULL,
    bundle_hash text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX bundle_stage_created_idx ON bundle (stage_id, created_at DESC);

-- Gates and findings ----------------------------------------------------------
CREATE TABLE gate_def (
    id text NOT NULL,
    version int NOT NULL,
    stage_key text NOT NULL REFERENCES stage_def(key),
    pack_id text REFERENCES pack(id),
    name text NOT NULL,
    command text NOT NULL,
    parser text NOT NULL,
    blocking boolean NOT NULL,
    thresholds_json jsonb NOT NULL DEFAULT '{}'::jsonb,
    PRIMARY KEY (id, version)
);

CREATE TABLE gate_result (
    id uuid PRIMARY KEY,
    attempt_id uuid NOT NULL REFERENCES attempt(id) ON DELETE CASCADE,
    bundle_id uuid REFERENCES bundle(id) ON DELETE SET NULL,
    gate_def_id text NOT NULL,
    gate_def_version int NOT NULL,
    status gate_status NOT NULL,
    raw_output_ref text NOT NULL,
    score numeric,
    duration_ms int NOT NULL DEFAULT 0,
    run_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (gate_def_id, gate_def_version) REFERENCES gate_def (id, version)
);

CREATE INDEX gate_result_attempt_idx ON gate_result (attempt_id);
CREATE INDEX gate_result_bundle_idx ON gate_result (bundle_id);

CREATE TABLE finding (
    id uuid PRIMARY KEY,
    gate_result_id uuid NOT NULL REFERENCES gate_result(id) ON DELETE CASCADE,
    severity severity NOT NULL,
    rule_id text NOT NULL,
    location text NOT NULL,
    message text NOT NULL,
    fingerprint text NOT NULL,
    state finding_state NOT NULL DEFAULT 'open'
);

CREATE TABLE waiver (
    id uuid PRIMARY KEY,
    project_id uuid NOT NULL REFERENCES project(id) ON DELETE CASCADE,
    finding_fingerprint text NOT NULL,
    reason text NOT NULL,
    approver text NOT NULL,
    expires_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

-- Review and approval ---------------------------------------------------------
CREATE TABLE review (
    id uuid PRIMARY KEY,
    stage_id uuid NOT NULL REFERENCES stage(id) ON DELETE CASCADE,
    outer_round int NOT NULL,
    reviewer reviewer_kind NOT NULL,
    bundle_id uuid NOT NULL REFERENCES bundle(id),
    verdict review_verdict NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE defect (
    id uuid PRIMARY KEY,
    review_id uuid NOT NULL REFERENCES review(id) ON DELETE CASCADE,
    local_id text NOT NULL,
    severity severity NOT NULL,
    location text NOT NULL,
    description text NOT NULL,
    required_fix text NOT NULL,
    state defect_state NOT NULL DEFAULT 'open',
    change_log jsonb,
    UNIQUE (review_id, local_id)
);

CREATE TABLE approval (
    id uuid PRIMARY KEY,
    stage_id uuid NOT NULL REFERENCES stage(id) ON DELETE CASCADE,
    bundle_id uuid NOT NULL REFERENCES bundle(id),
    approver text NOT NULL,
    role approval_role NOT NULL,
    decision approval_decision NOT NULL,
    evidence_ref text NOT NULL,
    comment text NOT NULL DEFAULT '',
    signed_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE change_request (
    id uuid PRIMARY KEY,
    project_id uuid NOT NULL REFERENCES project(id) ON DELETE CASCADE,
    origin_stage_key text NOT NULL REFERENCES stage_def(key),
    description text NOT NULL,
    impact_json jsonb NOT NULL DEFAULT '{}'::jsonb,
    decision cr_decision NOT NULL DEFAULT 'open',
    decided_by text,
    decided_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now()
);

-- Models and routing ----------------------------------------------------------
CREATE TABLE provider (
    id text PRIMARY KEY,
    name text NOT NULL,
    allowed_data_classes data_class[] NOT NULL,
    terms_url text NOT NULL,
    terms_checked_on date,
    status text NOT NULL DEFAULT 'proposed'
);

CREATE TABLE model_registry (
    id text PRIMARY KEY,
    tier text NOT NULL,
    provider_id text NOT NULL REFERENCES provider(id),
    model_id text NOT NULL,
    family text NOT NULL,
    context_tokens int,
    supports_json_schema boolean NOT NULL DEFAULT false,
    enabled boolean NOT NULL DEFAULT true,
    checked_on date,
    UNIQUE (provider_id, model_id)
);

CREATE TABLE stage_model_pin (
    stage_key text NOT NULL REFERENCES stage_def(key),
    role model_role NOT NULL,
    tier text NOT NULL,
    primary_model_id text NOT NULL REFERENCES model_registry(id),
    fallback_model_ids text[] NOT NULL DEFAULT '{}',
    PRIMARY KEY (stage_key, role)
);

CREATE TABLE quota_state (
    provider_id text NOT NULL REFERENCES provider(id),
    model_id text NOT NULL,
    window_kind quota_window NOT NULL,   -- deviation: "window" is reserved in Postgres
    used int NOT NULL DEFAULT 0,
    "limit" int,
    resets_at timestamptz,
    circuit circuit_state NOT NULL DEFAULT 'closed',
    circuit_opened_at timestamptz,
    PRIMARY KEY (provider_id, model_id, window_kind)
);

-- Audit -----------------------------------------------------------------------
CREATE TABLE event_log (
    id bigserial PRIMARY KEY,
    ts timestamptz NOT NULL DEFAULT now(),
    project_id uuid,
    stage_id uuid,
    actor text NOT NULL,
    type text NOT NULL,
    payload_json jsonb NOT NULL DEFAULT '{}'::jsonb
);

CREATE INDEX event_log_project_idx ON event_log (project_id, id);

-- Invariants ------------------------------------------------------------------
-- Invariant 1: an attempt may only use a model whose provider allows the
-- project's data class. The router enforces this; this trigger is the second
-- line of defence required by the plan.
CREATE OR REPLACE FUNCTION check_attempt_data_class() RETURNS trigger AS $$
DECLARE
    v_class data_class;
    v_allowed data_class[];
BEGIN
    SELECT p.data_class, pr.allowed_data_classes
      INTO v_class, v_allowed
      FROM stage s
      JOIN project p ON p.id = s.project_id
      JOIN provider pr ON pr.id = NEW.provider_id
     WHERE s.id = NEW.stage_id;
    IF v_class IS NULL THEN
        RAISE EXCEPTION 'attempt % references an unknown stage/provider', NEW.id;
    END IF;
    IF NOT (v_class = ANY (v_allowed)) THEN
        RAISE EXCEPTION 'data boundary violation: provider % is not allowed for data class %',
            NEW.provider_id, v_class;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER attempt_data_class BEFORE INSERT ON attempt
FOR EACH ROW EXECUTE FUNCTION check_attempt_data_class();

-- Invariant 3: for one stage and round, the critic's model family must differ
-- from the author's.
CREATE OR REPLACE FUNCTION check_critic_family() RETURNS trigger AS $$
DECLARE
    v_critic_family text;
    v_author_family text;
BEGIN
    IF NEW.kind <> 'critic' THEN
        RETURN NEW;
    END IF;
    SELECT family INTO v_critic_family
      FROM model_registry WHERE provider_id = NEW.provider_id AND model_id = NEW.model_id;
    SELECT mr.family INTO v_author_family
      FROM attempt a
      JOIN model_registry mr ON mr.provider_id = a.provider_id AND mr.model_id = a.model_id
     WHERE a.stage_id = NEW.stage_id
       AND a.outer_round = NEW.outer_round
       AND a.kind <> 'critic'
     ORDER BY a.started_at
     LIMIT 1;
    IF v_author_family IS NOT NULL AND v_author_family = v_critic_family THEN
        RAISE EXCEPTION 'critic family % equals author family for stage % round %',
            v_critic_family, NEW.stage_id, NEW.outer_round;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER attempt_critic_family BEFORE INSERT ON attempt
FOR EACH ROW EXECUTE FUNCTION check_critic_family();

-- Invariant 5: artifact version content never changes. A fix is a new version.
CREATE OR REPLACE FUNCTION forbid_artifact_content_change() RETURNS trigger AS $$
BEGIN
    IF NEW.content_hash <> OLD.content_hash
       OR NEW.storage_ref <> OLD.storage_ref
       OR NEW.version_no <> OLD.version_no
       OR NEW.artifact_id <> OLD.artifact_id THEN
        RAISE EXCEPTION 'artifact_version content is immutable (version %)', OLD.id;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER artifact_version_immutable BEFORE UPDATE ON artifact_version
FOR EACH ROW EXECUTE FUNCTION forbid_artifact_content_change();

CREATE OR REPLACE FUNCTION forbid_artifact_version_delete() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'artifact_version rows are never deleted (version %)', OLD.id;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER artifact_version_no_delete BEFORE DELETE ON artifact_version
FOR EACH ROW EXECUTE FUNCTION forbid_artifact_version_delete();

-- Invariant 7: project.data_class never changes after creation.
CREATE OR REPLACE FUNCTION forbid_data_class_change() RETURNS trigger AS $$
BEGIN
    IF NEW.data_class <> OLD.data_class THEN
        RAISE EXCEPTION 'project.data_class is immutable (% -> %)', OLD.data_class, NEW.data_class;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER project_data_class_immutable BEFORE UPDATE ON project
FOR EACH ROW EXECUTE FUNCTION forbid_data_class_change();

-- Invariant 2 (database half): an approval must reference the stage's current
-- bundle when it is recorded. The orchestrator re-checks this at advance time,
-- because a newer bundle can be created after an approval.
CREATE OR REPLACE FUNCTION check_approval_bundle() RETURNS trigger AS $$
DECLARE
    v_current uuid;
BEGIN
    SELECT id INTO v_current
      FROM bundle WHERE stage_id = NEW.stage_id
     ORDER BY created_at DESC, id DESC
     LIMIT 1;
    IF v_current IS DISTINCT FROM NEW.bundle_id THEN
        RAISE EXCEPTION 'approval references bundle % but the stage current bundle is %',
            NEW.bundle_id, v_current;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER approval_bundle_current BEFORE INSERT ON approval
FOR EACH ROW EXECUTE FUNCTION check_approval_bundle();

-- Audit log is append-only.
CREATE OR REPLACE FUNCTION forbid_event_mutation() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'event_log is append-only';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER event_log_no_update BEFORE UPDATE OR DELETE ON event_log
FOR EACH ROW EXECUTE FUNCTION forbid_event_mutation();
