CREATE TABLE golf_course_notes (
    course_date date PRIMARY KEY,
    note text NOT NULL CHECK (length(trim(note)) BETWEEN 1 AND 500)
);
