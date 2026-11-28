ALTER TABLE golf_bookings ADD COLUMN contact_phone text CHECK (length(contact_phone) <= 40);
