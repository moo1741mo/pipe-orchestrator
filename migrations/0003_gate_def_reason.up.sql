-- 0003: a gate definition version bump carries its reason (M1 review D-12).
-- The M1 gate battery changed between rounds; without a stored reason a reader
-- cannot tell a deliberate version bump from a gate that quietly disappeared.
ALTER TABLE gate_def ADD COLUMN version_reason text NOT NULL DEFAULT '';
