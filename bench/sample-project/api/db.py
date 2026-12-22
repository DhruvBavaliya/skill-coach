import sqlite3


def connect():
    return sqlite3.connect("orders.db", timeout=5)


def find_user(email):
    row = connect().execute("SELECT id, email, hash FROM users WHERE email = ?", (email,)).fetchone()
    return dict(zip(("id", "email", "hash"), row)) if row else None


def save_order(user_id, items, total):
    with connect() as db:
        db.execute("INSERT INTO orders (user_id, items, total) VALUES (?, ?, ?)", (user_id, items, total))
