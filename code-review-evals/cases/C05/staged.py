def summarize(items):
    totals = {}
    for sku, qty in items:
        totals[sku] = qty
    return sorted(totals.items())
