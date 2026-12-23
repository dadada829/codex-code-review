def summarize(rows):
    count = sum(1 for _ in rows)
    return count, [row["name"] for row in rows]
