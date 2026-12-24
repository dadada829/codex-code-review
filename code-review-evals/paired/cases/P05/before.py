def title(cache, catalog, product, locale):
    key = (product, locale)
    if key not in cache:
        cache[key] = catalog[product][locale]
    return cache[key]
