"""测试审查教学示例。用同一条约定对照会漏检、会误报和能识别错误的检查。"""
import asyncio
import unittest


class TestReviewExamples(unittest.TestCase):
    def test_same_turn_observer_can_run_before_cleanup(self):
        async def observe(inline):
            loop = asyncio.get_running_loop()
            active = {"export"}
            cleaned = asyncio.Event()
            snapshots = []

            def cleanup():
                active.remove("export")
                cleaned.set()

            def finish():
                if inline:
                    cleanup()
                else:
                    loop.call_soon(cleanup)

            # 模拟两个计时器均已到期，先恢复工作，再恢复检查者。
            loop.call_soon(finish)
            loop.call_soon(lambda: snapshots.append(bool(active)))
            await asyncio.wait_for(cleaned.wait(), timeout=2)
            return snapshots, bool(active)

        self.assertEqual(asyncio.run(observe(False)), ([True], False))
        self.assertEqual(asyncio.run(observe(True)), ([False], False))

    def test_success_without_running_target(self):
        reached = []

        class Sample(unittest.TestCase):
            @unittest.skip("当前平台未启用导出")
            def test_export(self):
                reached.append("export")

        empty = unittest.TestSuite().run(unittest.TestResult())
        skipped = Sample("test_export").run()
        self.assertTrue(empty.wasSuccessful())
        self.assertTrue(skipped.wasSuccessful())
        self.assertEqual(empty.testsRun, 0)
        self.assertEqual(skipped.testsRun, 1)
        self.assertEqual(len(skipped.skipped), 1)
        self.assertEqual(reached, [])

    def test_shared_calculation_hides_wrong_units(self):
        # 约定 2 秒必须传给计时器 2000 毫秒。复用被测换算会让两边一起出错。
        def schedule(seconds, convert):
            return {"delay_ms": convert(seconds)}

        def wrong(seconds):
            return seconds * 100

        timer = schedule(2, wrong)
        self.assertEqual(timer["delay_ms"], wrong(2))
        with self.assertRaises(AssertionError):
            self.assertEqual(timer["delay_ms"], 2000)
        self.assertEqual(schedule(2, lambda s: s * 1000)["delay_ms"], 2000)

    def test_stub_bypasses_export_logic(self):
        # 导出应按顺序保留每一行。只替换外部存储，才能观察真实写入的内容。
        def export(rows, encode, write):
            write(encode(rows))

        def check(encode):
            files = []
            export(["A", "B"], encode, files.append)
            self.assertEqual(files, ["A\nB"])

        check(lambda rows: "A\nB")  # 替身直接提供了期望值
        with self.assertRaises(AssertionError):
            check(lambda rows: "\n".join(rows[:1]))
        check("\n".join)

    def test_setup_can_raise_the_expected_exception(self):
        calls = []

        def save(quantity):
            calls.append(quantity)  # 漏掉了负数校验

        with self.assertRaises(ValueError):
            save(int("invalid"))
        self.assertEqual(calls, [])

        # 先准备合法的整数，再只检查 save 是否拒绝负数。
        quantity = int("-1")
        with self.assertRaises(AssertionError):
            self.assertRaises(ValueError, save, quantity)
        self.assertEqual(calls, [-1])

    def test_unordered_results_still_preserve_duplicates(self):
        # 接口允许调换顺序，要求保留重复项。
        expected = ["A", "A", "B"]
        missing = ["A", "B"]
        reordered = ["B", "A", "A"]
        self.assertEqual(set(missing), set(expected))
        with self.assertRaises(AssertionError):
            self.assertCountEqual(missing, expected)
        with self.assertRaises(AssertionError):
            self.assertEqual(reordered, expected)
        self.assertCountEqual(reordered, expected)

    def test_retry_after_lost_response(self):
        # 首次请求已经写入。相同编号重试应去重，不同编号的同一内容应保留。
        def replay(write):
            records = []
            for request_id in (1, 1, 2):
                write(records, (request_id, "A"))
            return records

        def by_id(records, row):
            if all(saved[0] != row[0] for saved in records):
                records.append(row)

        def by_content(records, row):
            if all(saved[1] != row[1] for saved in records):
                records.append(row)

        expected = [(1, "A"), (2, "A")]
        self.assertEqual(replay(by_id), expected)
        self.assertEqual(replay(list.append), [(1, "A"), (1, "A"), (2, "A")])
        self.assertEqual(replay(by_content), [(1, "A")])

    def test_hidden_job_can_still_occupy_the_only_slot(self):
        def cancel_and_retry(release):
            jobs = {}

            def submit(key):
                if jobs:
                    return False
                jobs[key] = "running"
                return True

            def running():
                return [k for k, state in jobs.items() if state == "running"]

            self.assertTrue(submit("A"))
            self.assertEqual(running(), ["A"])
            self.assertFalse(submit("B"))
            jobs["A"] = "cancelled"
            if release:
                del jobs["A"]
            self.assertNotIn("A", running())  # 两种实现都能隐藏已取消任务
            return submit("B")

        self.assertFalse(cancel_and_retry(release=False))
        self.assertTrue(cancel_and_retry(release=True))

    def test_returning_from_stop_does_not_prove_worker_exit(self):
        async def observe(stop_worker):
            started = asyncio.Event()
            release = asyncio.Event()
            writes = []

            async def worker():
                started.set()
                await release.wait()
                writes.append("saved")

            task = asyncio.create_task(worker())
            await started.wait()
            if stop_worker:
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
            self.assertEqual(writes, [])  # 尚未放行，继续运行的任务也能通过
            release.set()
            if not task.cancelled():
                await task
            return task.cancelled(), writes

        self.assertEqual(asyncio.run(observe(False)), (False, ["saved"]))
        self.assertEqual(asyncio.run(observe(True)), (True, []))
