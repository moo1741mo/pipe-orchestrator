-- 0001 orders
CREATE TABLE account (
    id uuid PRIMARY KEY,
    billing_email text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE "order" (
    id uuid PRIMARY KEY,
    account_id uuid NOT NULL REFERENCES account (id) ON DELETE RESTRICT,
    total_minor bigint NOT NULL CHECK (total_minor > 0),
    currency char(3) NOT NULL,
    status text NOT NULL CHECK (status IN ('draft', 'confirmed', 'cancelled')),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX order_account_created_idx ON "order" (account_id, created_at DESC);

CREATE TABLE attachment (
    id uuid PRIMARY KEY,
    order_id uuid NOT NULL REFERENCES "order" (id) ON DELETE CASCADE,
    storage_key text NOT NULL,
    byte_size integer NOT NULL CHECK (byte_size <= 10485760)
);
