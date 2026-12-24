async def book(stock, lock, store):
    if not stock["left"]:
        return False
    async with lock:
        await store()
        stock["left"] -= 1
        return True
