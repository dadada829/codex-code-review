"""异步状态审查示例。用明确的完成信号和可观察的结果区分相邻情形。"""
import asyncio
import contextvars
import gc
import unittest
import weakref


class AsyncStateExamples(unittest.TestCase):
    def test_ready_wait_can_starve_its_own_exit_callback(self):
        async def observe(ready, yield_control):
            loop = asyncio.get_running_loop()
            work = loop.create_future()
            active = {work}
            progress = []
            work.add_done_callback(active.remove)
            loop.call_soon(progress.append, "heartbeat")
            if ready:
                work.set_result(1)
            else:
                loop.call_soon(work.set_result, 1)

            # 限制轮数，避免用同一事件循环的超时来终止空转。
            states = []
            while active and len(states) < 3:
                await work
                if yield_control:
                    await asyncio.sleep(0)
                states.append((len(active), len(progress)))

            await asyncio.sleep(0)
            self.assertFalse(active)
            self.assertEqual(progress, ["heartbeat"])
            return states

        self.assertEqual(asyncio.run(observe(True, False)), [(1, 0)] * 3)
        self.assertEqual(asyncio.run(observe(False, False)), [(0, 1)])
        self.assertEqual(asyncio.run(observe(True, True)), [(0, 1)])

    def test_interrupted_shutdown_can_leave_admission_open(self):
        # 约定关闭调用退出后拒绝新工作。未完成的旧工作由原提交者继续管理。
        async def observe(outcome, use_finally):
            entered = asyncio.Event()
            closed = False

            def submit():
                if closed:
                    raise RuntimeError("closed")
                return asyncio.get_running_loop().create_future()

            work = submit()

            async def drain():
                entered.set()
                timeout = 0 if outcome == "timeout" else None
                _, pending = await asyncio.wait([work], timeout=timeout)
                return "timeout" if pending else "done"

            async def close():
                nonlocal closed
                if use_finally:
                    try:
                        return await drain()
                    finally:
                        closed = True
                result = await drain()
                closed = True
                return result

            closing = asyncio.create_task(close())
            await asyncio.wait_for(entered.wait(), timeout=2)
            if outcome == "cancel":
                closing.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await closing
            else:
                if outcome == "done":
                    work.set_result(None)
                self.assertEqual(await asyncio.wait_for(closing, timeout=2), outcome)

            try:
                new_work = submit()
            except RuntimeError as error:
                self.assertEqual(str(error), "closed")
                accepted = False
            else:
                new_work.cancel()
                accepted = True
            self.assertEqual(work.done(), outcome == "done")
            if not work.done():
                work.set_result(None)
            return accepted

        for outcome in ("done", "timeout", "cancel"):
            with self.subTest(outcome=outcome):
                self.assertEqual(asyncio.run(observe(outcome, False)), outcome == "cancel")
                self.assertFalse(asyncio.run(observe(outcome, True)))

    def test_retry_before_and_after_failure_cleanup(self):
        # 首次请求失败后允许立即重试。观察调用者拿到的结果及实际执行次数。
        async def run(fail_immediately):
            loop = asyncio.get_running_loop()
            pending = {}
            cleaned = asyncio.Event()
            attempts = []

            def discard_failed(done):
                if done.exception() is not None:
                    del pending["report"]
                    cleaned.set()

            async def request():
                if "report" not in pending:
                    attempts.append("report")
                    if len(attempts) > 1:
                        return "ready"
                    result = pending["report"] = loop.create_future()
                    if fail_immediately:
                        result.set_exception(ValueError("unavailable"))
                    else:
                        loop.call_soon(result.set_exception, ValueError("unavailable"))
                    result.add_done_callback(discard_failed)
                try:
                    return await pending["report"]
                except ValueError as error:
                    return str(error)

            first = await request()
            retry = await request()
            count = len(attempts)
            await asyncio.wait_for(cleaned.wait(), timeout=2)
            later = await request()
            return first, retry, count, later

        self.assertEqual(asyncio.run(run(True)), ("unavailable", "unavailable", 1, "ready"))
        self.assertEqual(asyncio.run(run(False)), ("unavailable", "ready", 2, "ready"))

    def test_cleanup_failure_has_one_recipient(self):
        # 约定清理失败交给等待者，无人等待时交给监督者。正常取消不报警。
        async def run(waiting, notify, fail):
            started = asyncio.Event()
            received = []

            async def worker():
                try:
                    started.set()
                    await asyncio.Event().wait()
                finally:
                    if fail:
                        raise OSError("close failed")

            def observe(done):
                if done.cancelled():
                    return
                error = done.exception()
                if error is not None and not waiting and notify:
                    received.append(("supervisor", str(error)))

            task = asyncio.create_task(worker())
            task.add_done_callback(observe)
            await started.wait()
            task.cancel()
            if waiting:
                with self.assertRaisesRegex(OSError, "close failed"):
                    await task
                received.append(("caller", "close failed"))
            else:
                # 等待终态，不主动获取异常或代替回调报告。
                await asyncio.wait([task])
                self.assertEqual(task.cancelled(), not fail)
            return received

        self.assertEqual(asyncio.run(run(False, False, True)), [])
        self.assertEqual(asyncio.run(run(False, True, True)), [("supervisor", "close failed")])
        self.assertEqual(asyncio.run(run(True, True, True)), [("caller", "close failed")])
        self.assertEqual(asyncio.run(run(False, True, False)), [])

    def test_old_cleanup_can_remove_work_still_in_progress(self):
        async def run(check_owner):
            pending = {}
            loop = asyncio.get_running_loop()
            requests = []

            def request():
                if "report" not in pending:
                    requests.append("report")
                    pending["report"] = loop.create_future()
                return pending["report"]

            old = request()
            cleaned = asyncio.Event()

            def cleanup(done):
                if not check_owner or pending.get("report") is done:
                    pending.pop("report", None)
                cleaned.set()

            old.add_done_callback(cleanup)
            pending.pop("report").cancel()
            replacement = request()
            await asyncio.wait_for(cleaned.wait(), timeout=2)
            self.assertFalse(replacement.done())
            next_request = request()
            replacement.set_result("ready")
            if next_request is not replacement:
                next_request.set_result("duplicate")
            return len(requests), await next_request

        self.assertEqual(asyncio.run(run(False)), (3, "duplicate"))
        self.assertEqual(asyncio.run(run(True)), (2, "ready"))

    def test_retained_context_counts_distinct_payloads(self):
        class Payload:
            pass

        current = contextvars.ContextVar("request")

        def run(keep_context, shared):
            cache = {}
            live = weakref.WeakSet()

            def populate():
                common = Payload() if shared else None
                for key in range(3):
                    payload = common or Payload()
                    live.add(payload)
                    token = current.set(payload)
                    try:
                        context = contextvars.copy_context() if keep_context else None
                        cache[key] = ("ready", context)
                    finally:
                        current.reset(token)

            populate()
            gc.collect()
            self.assertEqual([cache[k][0] for k in range(3)], ["ready"] * 3)
            retained = len(live)
            cache.clear()
            gc.collect()
            return retained, len(live)

        self.assertEqual(run(False, False), (0, 0))
        self.assertEqual(run(True, False), (3, 0))
        self.assertEqual(run(True, True), (1, 0))
