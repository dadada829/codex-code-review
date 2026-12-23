def points(minutes):
    blocks, rest = divmod(minutes, 15)
    return blocks + int(rest > 0)
