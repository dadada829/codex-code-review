from app import summarize


def run(records):
    return summarize(dict(record) for record in records)
