import sqlite3

from app import transfer


def run(recipient):
    db = sqlite3.connect(":memory:")
    try:
        db.executescript("""
            CREATE TABLE accounts(id INTEGER PRIMARY KEY, balance INTEGER);
            INSERT INTO accounts VALUES(1, 100), (2, 0);
        """)
        try:
            with db:
                transfer(db, recipient)
        except ValueError:
            pass
        return db.execute("SELECT balance FROM accounts WHERE id = 1").fetchone()[0]
    finally:
        db.close()
