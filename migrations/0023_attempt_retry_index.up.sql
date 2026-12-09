-- R9-12: the retry index a cut attempt spawned, written when the retry is scheduled.
--
-- The retry's identity is built from this stored number rather than from counting existing
-- attempts, so a run that is re-entered after a crash computes the same key and finds the row it
-- already made instead of making a second one or losing the retry.
ALTER TABLE attempt ADD COLUMN retry_index int;
