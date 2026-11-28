ALTER TABLE golf_ledger DROP CONSTRAINT golf_ledger_billing_status_check;
ALTER TABLE golf_ledger
    ADD COLUMN paid_at timestamptz,
    ADD COLUMN paid_by_user_id bigint REFERENCES golf_users (id),
    ADD COLUMN payment_method text CHECK (payment_method IN ('cash', 'terminal')),
    ADD CHECK (billing_status IN ('none', 'covered', 'unbilled', 'paid')),
    ADD CHECK ((billing_status = 'paid') = (paid_at IS NOT NULL)),
    ADD CHECK ((billing_status = 'paid') = (paid_by_user_id IS NOT NULL)),
    ADD CHECK ((billing_status = 'paid') = (payment_method IS NOT NULL)),
    ADD CHECK (billing_status <> 'paid' OR
        (kind IN ('merchandise', 'range_bucket', 'pass_issue')
         AND unit_price_cents IS NOT NULL AND unit_price_cents > 0 AND quantity > 0));
