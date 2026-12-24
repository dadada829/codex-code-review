def update(data, cache, value):
    data["title"] = value
    cache.pop("title", None)
