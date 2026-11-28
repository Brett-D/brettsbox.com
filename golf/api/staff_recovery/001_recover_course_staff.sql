-- Approved through GitHub deployment; never create an account or reset its password.
DO $$
BEGIN
    UPDATE golf_users SET role = 'staff'
    WHERE email = 'brett@agatebeachgolf.net';
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Staff recovery requires the existing account brett@agatebeachgolf.net; sign up before retrying deployment';
    END IF;
END;
$$;
