-- Tables for running the SQL examples of the notes (see quality.json)
CREATE TABLE products (id int PRIMARY KEY, name text, price int, active bool DEFAULT true, stock int CHECK (stock >= 0));
INSERT INTO products VALUES (1, 'Sticker', 1900, true, 1);
CREATE TABLE jobs (id int PRIMARY KEY, kind text, run_at timestamptz DEFAULT now(), done_at timestamptz, failed_at timestamptz);
INSERT INTO jobs (id, kind) VALUES (1, 'email');
CREATE TABLE payments (id int PRIMARY KEY, order_id int, accepted bool);
