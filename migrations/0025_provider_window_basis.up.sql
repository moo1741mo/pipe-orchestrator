-- R9-7: a measured window has a lifetime and a way to be superseded.
--
-- A row is written when a refusal measures the minute's budget, and it is a fact about that minute
-- and that account, not a permanent property: the provider may raise the limit, and the minute may
-- be shared with other traffic. Three things say which happened.
--
-- basis records how the number was learned: a refusal measured it, or an accepted call proved it is
-- at least as large as that call. contention_count counts refusals that arrived at or under the
-- stored limit, which is the minute being spent by something else on the same account rather than
-- the limit having moved, so the number stays and the contention is visible. measured_at is the
-- age: a measurement older than the staleness bound in src/pipe/failures.py is not used to decide a
-- wait, because a months-old number describes a limit that may no longer exist.
ALTER TABLE provider_window ADD COLUMN basis text NOT NULL DEFAULT 'refusal';
ALTER TABLE provider_window ADD COLUMN contention_count int NOT NULL DEFAULT 0;
