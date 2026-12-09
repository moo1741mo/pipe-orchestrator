-- M2 step 6, R9-6: requests are a resource of their own, and they run out on a different clock from
-- tokens. A provider's 429 names both: the body names the per-minute request ceiling, the
-- x-ratelimit-limit-requests header names the day's budget. Holding only the token window lets a
-- reservation succeed locally and be refused by the provider, which is the call this avoids.
ALTER TYPE quota_window ADD VALUE IF NOT EXISTS 'minute_requests';
ALTER TYPE quota_window ADD VALUE IF NOT EXISTS 'day_requests';
