from app import title


def run(locales):
    catalog = {7: {"en": "Tea", "fr": "Thé"}}
    cache = {}
    return [title(cache, catalog, 7, lang) for lang in locales]
