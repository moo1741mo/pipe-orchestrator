-- An automated reviewer is a role with a verdict artifact, not a phrase in a comment.
--
-- The enum had three human roles and nothing else, so an automated check could only be recorded
-- by borrowing a human role - which is how a general instruction became a client approval on
-- record. The role is added, and the verdict is a stored artifact whose sha256 is the approval's
-- evidence reference, so the approval names a document that exists and a reviewer whose verdict
-- can be re-read. An approval in this role is refused unless that artifact is on record for the
-- same bundle and says pass.
ALTER TYPE approval_role ADD VALUE IF NOT EXISTS 'automated_reviewer';

CREATE TABLE reviewer_verdict (
    id uuid PRIMARY KEY,
    stage_id uuid NOT NULL REFERENCES stage(id) ON DELETE CASCADE,
    bundle_id uuid NOT NULL REFERENCES bundle(id),
    reviewer text NOT NULL CHECK (length(btrim(reviewer)) > 0),
    verdict text NOT NULL CHECK (verdict IN ('pass', 'fail', 'escalate')),
    artifact_hash text NOT NULL CHECK (artifact_hash ~ '^[0-9a-f]{64}$'),
    storage_ref text NOT NULL,
    note text NOT NULL DEFAULT '',
    recorded_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (bundle_id, reviewer, artifact_hash)
);

CREATE INDEX reviewer_verdict_bundle_idx ON reviewer_verdict (bundle_id, reviewer);
