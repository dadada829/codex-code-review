from app import update


def read(data, cache):
    if "title" not in cache:
        cache["title"] = data["title"]
    return cache["title"]


def run(value):
    data, cache = {"title": "old"}, {}
    read(data, cache)
    update(data, cache, value)
    cache.clear()
    return read(data, cache)
