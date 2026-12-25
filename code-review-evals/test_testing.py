"""测试审查教学示例。用同一条约定对照会漏检、会误报和能识别错误的检查。"""
import unittest


class TestReviewExamples(unittest.TestCase):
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
