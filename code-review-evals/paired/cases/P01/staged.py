def transfer(db, recipient):
    db.execute("UPDATE accounts SET balance = balance - 20 WHERE id = 1")
    db.commit()
    credit = db.execute("UPDATE accounts SET balance = balance + 20 WHERE id = ?", (recipient,))
    if not credit.rowcount:
        raise ValueError("unknown recipient")
