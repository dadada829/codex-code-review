async def book(stock, lock, store):
    async with lock:
        if not stock["left"]:
            return False
        await store()
        stock["left"] -= 1
        return True
