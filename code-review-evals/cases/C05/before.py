def summarize(items):
    totals = {}
    for sku, qty in items:
        totals[sku] = totals.get(sku, 0) + qty
    return list(totals.items())
