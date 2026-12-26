"""用独立的小例子核对隐式调用和对象生命周期。只验证路径上可观察的事实。"""
import asyncio
import inspect
import io
import unittest


class DispatchExamples(unittest.TestCase):
    def test_documented_keyword_must_reach_the_implementation(self):
        # 公开示例 export(limit=2) 应返回前两条，省略时返回全部。
        def read(count=None):
            return ["a", "b", "c"][:count]

        def dropped(count=None, **options):
            return read(count)

        def export(limit=None):
            return read(count=limit)

        for entry in (read, dropped, export):
            self.assertEqual(entry(), ["a", "b", "c"])
            self.assertEqual(entry(2), ["a", "b"])
        with self.assertRaises(TypeError):
            read(limit=2)
        self.assertEqual(dropped(limit=2), ["a", "b", "c"])
        self.assertEqual(export(limit=2), ["a", "b"])

    def test_awaitable_result_may_not_support_direct_scheduling(self):
        async def fetch():
            return "ready"

        def cached():
            result = asyncio.get_running_loop().create_future()
            result.set_result("ready")
            return result

        async def check():
            self.assertEqual(await fetch(), await cached())
            self.assertEqual(await asyncio.create_task(fetch()), "ready")
            with self.assertRaises(TypeError):
                asyncio.create_task(cached())

        asyncio.run(check())

    def test_equal_dispatch_counts_can_hide_a_missing_receiver(self):
        # 批次完成后必须归档并更新统计，各一次。别名在登记时已转成正式名称。
        def finish_batch(resolve_alias):
            archive, stats = [], []
            handlers = {"store": archive.append, "count": stats.append}
            aliases = {"save": "store"}
            for requested in ("save", "count"):
                key = aliases.get(requested, requested) if resolve_alias else requested
                handlers.get(key, handlers["count"])("batch-7")
            return archive, stats

        baseline = finish_batch(True)
        changed = finish_batch(False)
        self.assertEqual(sum(map(len, baseline)), sum(map(len, changed)))
        self.assertEqual(baseline, (["batch-7"], ["batch-7"]))
        self.assertEqual(changed, ([], ["batch-7", "batch-7"]))

    def test_interchangeable_writers_preserve_the_same_delivery(self):
        # 约定允许任一在线写入器交付一次。切换接收者不会改变交付内容。
        def deliver(preferred_online):
            primary, backup = [], []
            write = primary.append if preferred_online else backup.append
            write("batch-7")
            return primary, backup

        self.assertEqual(deliver(True), (["batch-7"], []))
        self.assertEqual(deliver(False), ([], ["batch-7"]))

    def test_subscription_and_delivery_must_use_the_same_key(self):
        def import_batch(subscription, normalize):
            aliases = {"done": "batch.completed"}
            received = []
            receivers = {}
            key = aliases.get(subscription, subscription) if normalize else subscription
            receivers.setdefault(key, []).append(received.append)
            for receive in receivers.get("batch.completed", []):
                receive("batch-7")
            return len(receivers), received

        self.assertEqual(import_batch("done", False), (1, []))
        self.assertEqual(import_batch("batch.completed", False), (1, ["batch-7"]))
        self.assertEqual(import_batch("done", True), (1, ["batch-7"]))

    def test_storage_and_binding_change_what_the_caller_gets(self):
        class Formatter:
            def render(self, row):
                return row.upper()

        class Compact:
            __slots__ = ("render",)

        regular = Formatter()
        self.assertIs(regular.render.__self__, regular)
        self.assertEqual(regular.render("Row"), "ROW")

        def lowercase(row):
            return row.lower()

        regular.render = lowercase
        compact = Compact()
        missing = object()
        self.assertIs(getattr(compact, "render", missing), missing)
        compact.render = None
        self.assertIsNone(getattr(compact, "render", missing))
        compact.render = lowercase

        # 运行时结果相同，静态扫描取得的对象不同。
        for formatter in (regular, compact):
            self.assertIs(formatter.render, lowercase)
            self.assertEqual(formatter.render("Row"), "row")
        self.assertIs(inspect.getattr_static(regular, "render"), lowercase)
        self.assertIs(inspect.getattr_static(compact, "render"), Compact.render)
        self.assertFalse(callable(Compact.render))

    def test_wrapper_lookup_can_still_trigger_lazy_loading(self):
        reads = []

        class Source:
            @property
            def schema(self):
                reads.append("load")
                return "columns"

        class View:
            source = Source()

        source = inspect.getattr_static(View(), "source")
        self.assertIs(inspect.getattr_static(source, "schema"), Source.schema)
        self.assertEqual(reads, [])
        self.assertEqual(getattr(source, "schema"), "columns")
        self.assertEqual(reads, ["load"])

    def test_bound_writer_after_rotation_and_snapshot_contract(self):
        with io.StringIO() as old, io.StringIO() as new:
            active = old
            snapshot = active.write

            def current(row):
                return active.write(row)

            current("first")
            active = new
            snapshot(" from original job")
            current("second")
            self.assertEqual(old.getvalue(), "first from original job")
            self.assertEqual(new.getvalue(), "second")
            old.close()
            with self.assertRaises(ValueError):
                snapshot("third")
            current("third")
            self.assertEqual(new.getvalue(), "secondthird")

    def test_partial_registration_can_block_retry(self):
        def register(names, ready, publish_early):
            if "report" in names:
                raise KeyError("duplicate")
            if publish_early:
                names.add("report")
            if not ready:
                raise ValueError("missing destination")
            if not publish_early:
                names.add("report")

        for early in (True, False):
            with self.subTest(publish_early=early):
                names = set()
                with self.assertRaises(ValueError):
                    register(names, ready=False, publish_early=early)
                if early:
                    with self.assertRaises(KeyError):
                        register(names, ready=True, publish_early=early)
                else:
                    register(names, ready=True, publish_early=early)
                    self.assertEqual(names, {"report"})
