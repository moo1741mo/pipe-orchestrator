-- What the stage declared, and what the call actually sent.
--
-- A stage can declare an effort its pinned model does not take: a non-reasoning model has no
-- effort to send, and sending one would be a 400. Dropping the value silently would leave no trace
-- that the stage asked for depth it did not get, so both are recorded: declared is what stage_def
-- said, applied is what went on the wire, and NULL in applied with a value in declared is the
-- honest record of a request that could not be honoured.
ALTER TABLE attempt ADD COLUMN reasoning_effort_declared text;
ALTER TABLE attempt ADD COLUMN reasoning_effort_applied text;
