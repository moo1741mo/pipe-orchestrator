-- Refuse to go back while any attempt records the value this round added: dropping the constraint
-- would leave rows that no other constraint can describe, and a down migration that silently
-- rewrote evidence would be worse than one that stops.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM attempt WHERE serving_transport = 'browser') THEN
        RAISE EXCEPTION
            'attempt rows record serving_transport = ''browser''; this round cannot be undone '
            'without losing what served those attempts';
    END IF;
END
$$;

ALTER TABLE attempt
    DROP CONSTRAINT IF EXISTS attempt_serving_transport_known;

ALTER TABLE attempt
    ADD CONSTRAINT attempt_serving_transport_known
    CHECK (serving_transport IS NULL OR serving_transport IN ('live', 'stub'))
    NOT VALID;
