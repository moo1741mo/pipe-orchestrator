-- A stage served by the browser worker is neither live nor a stub, and saying so is not optional.
--
-- 'live' means a provider was dialled through a transport that demanded an activation and a quota
-- reservation. 'stub' means recorded fixture output and no call at all. A browser-served stage is a
-- real call that reached a real page and came back with a real answer, and it spent nothing,
-- because it drove a free consumer chat page rather than a metered API. Recording it as either of
-- the two existing values would be a lie in a column the review bundle reads: as 'live' it would
-- claim an activation and a reservation that never existed, as 'stub' it would claim the answer was
-- a fixture when it was not.
ALTER TABLE attempt
    DROP CONSTRAINT IF EXISTS attempt_serving_transport_known;

ALTER TABLE attempt
    ADD CONSTRAINT attempt_serving_transport_known
    CHECK (serving_transport IS NULL OR serving_transport IN ('live', 'stub', 'browser'))
    NOT VALID;
