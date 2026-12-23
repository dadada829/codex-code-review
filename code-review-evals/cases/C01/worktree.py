def points(minutes):
    blocks, _ = divmod(minutes, 15)
    return blocks
