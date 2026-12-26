"""裁决端按需运行。会执行指定源码，仅用于可信副本。建议 Python 3.13。"""
import argparse
import asyncio
import inspect
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import weakref
from urllib.parse import quote


async def signals():
    from blinker import signal

    received = []
    sender = object()
    listener = received.append
    first = signal("ready")
    second = signal("ready")
    first.connect(listener, weak=False)
    second.send(sender)
    first.disconnect(listener)
    second.send(sender)
    return {"same_signal": first is second, "delivered_once": received == [sender]}


async def listeners():
    from pyee.base import EventEmitter

    emitter = EventEmitter()
    received = []
    emitter.on("done", received.append)
    emitter.emit("done", 1)
    emitter.remove_all_listeners("done")
    emitter.emit("done", 2)
    names = sorted(emitter.event_names()) if hasattr(emitter, "event_names") else None
    try:
        unknown = emitter.listeners("absent")
    except KeyError:
        unknown = "KeyError"
    return {"names_after_remove": names, "unknown": unknown, "received": received}


async def wrappers():
    from async_lru import alru_cache

    @alru_cache()
    async def read():
        return 1

    class Reader:
        @alru_cache()
        async def read(self):
            return 1

    def accepts_weakref(fn):
        try:
            return weakref.ref(fn)() is fn
        except TypeError:
            return False

    bound = Reader().read
    return {"weakref": [accepts_weakref(read), accepts_weakref(bound)],
            "coroutine": [inspect.iscoroutinefunction(read), inspect.iscoroutinefunction(bound)],
            "values": [await read(), await bound()]}


async def contains():
    from async_lru import alru_cache

    @alru_cache(maxsize=2)
    async def load(key):
        return key

    if not hasattr(load, "cache_contains"):
        return {"available": False}
    await load("a")
    await load("b")
    before = load.cache_info()
    present = load.cache_contains("a")
    same = before == load.cache_info()
    await load("c")
    return {"present": present, "same_stats": same, "evicted_a": not load.cache_contains("a")}


async def pending(action):
    from async_lru import alru_cache

    started, release, finished = asyncio.Event(), asyncio.Event(), asyncio.Event()
    calls = 0

    @alru_cache()
    async def load(key):
        nonlocal calls
        calls += 1
        number = calls
        if number == 1:
            started.set()
            try:
                await release.wait()
            finally:
                finished.set()
        return number

    first = asyncio.create_task(load("a"))
    try:
        await started.wait()
        if action != "normal_close":
            load.cache_invalidate("a")
        if action == "replace":
            second = await load("a")
            first.cancel()
            await asyncio.gather(first, return_exceptions=True)
            return [second, await load("a")]
        await load.cache_close()
        return finished.is_set()
    finally:
        release.set()
        await asyncio.gather(first, return_exceptions=True)
        await finished.wait()


async def cancellation():
    return {k: await pending(k) for k in ("normal_close", "invalidated_close", "replace")}


async def transaction():
    with tempfile.TemporaryDirectory() as directory:
        return await rollback_rows(Path(directory) / "probe.sqlite")


async def rollback_rows(path):
    from databases import Database

    db = Database("sqlite:///" + quote(path.as_posix()))
    async with db:
        await db.execute("CREATE TABLE sample (n INTEGER)")
        async with db.transaction(force_rollback=True):
            await db.execute("INSERT INTO sample VALUES (1)")
        await db.execute("INSERT INTO sample VALUES (2)")
    other = sqlite3.connect(path)
    try:
        return [r[0] for r in other.execute("SELECT n FROM sample ORDER BY n")]
    finally:
        other.close()


PROBES = {"R11": ("blinker", signals), "R12": ("async_lru", cancellation),
          "R13": ("pyee", listeners), "R14": ("databases", transaction),
          "R15": ("async_lru", contains), "R16": ("async_lru", wrappers)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=PROBES)
    parser.add_argument("src", type=Path, help="直接包含 Python 包的源码目录")
    args = parser.parse_args()
    src = args.src.resolve()
    pkg, probe = PROBES[args.case]
    if not (src / pkg / "__init__.py").is_file():
        parser.error(f"缺少 {pkg} 源码")
    sys.path.insert(0, str(src))
    print(json.dumps(asyncio.run(asyncio.wait_for(probe(), timeout=10))))
