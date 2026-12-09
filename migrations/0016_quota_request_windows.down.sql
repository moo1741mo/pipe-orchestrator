-- Postgres cannot remove a value from an enum, so the down file clears the rows that use the new
-- values and leaves the type alone. The up file is idempotent, so a down-then-up cycle returns to
-- the same schema rather than failing on a value that is already there.
DELETE FROM quota_state WHERE window_kind IN ('minute_requests', 'day_requests');
