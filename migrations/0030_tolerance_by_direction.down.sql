DELETE FROM quota_tolerance WHERE id IN ('initial-input', 'initial-output');

ALTER TABLE quota_tolerance DROP COLUMN direction;
