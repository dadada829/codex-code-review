import asyncio

from app import book


async def store():
    await asyncio.sleep(0)


async def run():
    stock, lock = {"left": 1}, asyncio.Lock()
    results = await asyncio.gather(book(stock, lock, store), book(stock, lock, store))
    return sum(results), stock["left"]
