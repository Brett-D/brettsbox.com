ALTER TABLE golf_bookings ADD COLUMN payment_preference text NOT NULL DEFAULT 'course'
    CHECK (payment_preference IN ('course', 'online'));

ALTER TABLE golf_ledger ADD COLUMN discount_cents bigint NOT NULL DEFAULT 0
    CHECK (discount_cents = 0 OR (discount_cents > 0 AND billing_status = 'paid'
           AND discount_cents < quantity::bigint * unit_price_cents));
