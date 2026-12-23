def retries(settings):
    value = settings.get("retries")
    return 3 if value is None else value
