def summarize(rows):
    names = [row["name"] for row in rows]
    return len(names), names
