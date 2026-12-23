def snapshot(events):
    result = {}
    for key, status in events:
        result[key] = status
    return result
