"""Save the order and the email job together, or lose the email in a crash."""

import sqlite3


class Crash(Exception):
    pass


def shop() -> sqlite3.Connection:
    db = sqlite3.connect(":memory:")
    db.executescript(
        "CREATE TABLE orders (id INTEGER, status TEXT);"
        "CREATE TABLE jobs (kind TEXT, done INTEGER DEFAULT 0);"
        "INSERT INTO orders VALUES (1, 'pending');"
    )
    return db


def run_worker(db: sqlite3.Connection) -> list[str]:
    jobs = [row[0] for row in db.execute("SELECT kind FROM jobs WHERE done = 0")]
    db.execute("UPDATE jobs SET done = 1")
    return jobs


sent: list[str] = []
db = shop()
try:
    with db:
        db.execute("UPDATE orders SET status = 'paid'")
    raise Crash  # the program dies before the next line
    sent.append("email")
except Crash:
    pass
print("commit, then send:", db.execute("SELECT status FROM orders").fetchone()[0], sent)

db = shop()
try:
    with db:  # one transaction for both rows
        db.execute("UPDATE orders SET status = 'paid'")
        db.execute("INSERT INTO jobs (kind) VALUES ('email')")
    raise Crash
except Crash:
    pass
print("outbox:", db.execute("SELECT status FROM orders").fetchone()[0], run_worker(db))
