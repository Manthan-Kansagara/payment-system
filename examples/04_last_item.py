"""Two buyers, one item. Read-then-write sells it twice; one UPDATE does not."""

import sqlite3

db = sqlite3.connect(":memory:")
db.execute("CREATE TABLE products (name TEXT, stock INTEGER)")


def stock() -> int:
    return db.execute("SELECT stock FROM products").fetchone()[0]


db.execute("INSERT INTO products VALUES ('Darjeeling', 1)")
seen_by_asha, seen_by_meera = stock(), stock()  # both read before either writes
sold = 0
for seen in (seen_by_asha, seen_by_meera):
    if seen >= 1:
        db.execute("UPDATE products SET stock = ?", (seen - 1,))
        sold += 1
print(f"check, then write: sold {sold}, stock says {stock()}")

db.execute("UPDATE products SET stock = 1")
sold = 0
for buyer in ("Asha", "Meera"):
    done = db.execute("UPDATE products SET stock = stock - 1 WHERE stock >= 1").rowcount
    print(f"{buyer}: {'reserved' if done else 'sold out'}")
    sold += done
print(f"one statement: sold {sold}, stock says {stock()}")
