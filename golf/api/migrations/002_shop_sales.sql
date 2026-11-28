ALTER TABLE golf_products DROP CONSTRAINT golf_products_kind_check;
ALTER TABLE golf_products ADD CONSTRAINT golf_products_kind_check
    CHECK (kind IN ('green_fee', 'punch_card', 'membership', 'range_bucket',
                    'riding_cart_rental', 'pull_cart_rental', 'club_rental', 'merchandise'));

ALTER TABLE golf_ledger ADD COLUMN product_name text;
ALTER TABLE golf_ledger ADD COLUMN sale_key uuid UNIQUE;
