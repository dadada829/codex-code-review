"""缺陷分级教学示例。验证判断所需的事实，级别由审查者结合约定判断。"""
import unittest


class SeverityExamples(unittest.TestCase):
    def test_wrong_entry_point_and_release_decision(self):
        rows = ["A", "B"]

        def verify_batch(export):
            return export(rows) == rows

        def wrong_check(export):
            # 名义上验证整批，实际上每次只导出一行。
            return all(export([row]) == [row] for row in rows)

        def release(export, checks):
            return all(check(export) for check in checks)

        def first_only(batch):
            return batch[:1]

        self.assertTrue(wrong_check(first_only))
        self.assertFalse(verify_batch(first_only))
        self.assertFalse(release(first_only, [wrong_check, verify_batch]))
        self.assertTrue(release(first_only, [wrong_check]))
        self.assertTrue(release(list, [wrong_check, verify_batch]))

    def test_decimal_text_for_display_and_fixed_width_import(self):
        # 显示标签承诺两位小数。导入器还要求金额恰好五个字符。
        amount = 12.5
        expected = format(amount, ".2f")
        shortened = str(amount)
        self.assertEqual((expected, shortened), ("12.50", "12.5"))
        self.assertEqual(float(shortened), amount)
        self.assertEqual(format(float(shortened), ".2f"), expected)

        def import_amount(text):
            if len(text) != 5:
                raise ValueError("invalid field width")
            return float(text)

        self.assertEqual(import_amount(expected), amount)
        with self.assertRaisesRegex(ValueError, "invalid field width"):
            import_amount(shortened)
        # 相同改动对末位非零的输入没有影响。
        self.assertEqual(import_amount(str(12.51)), 12.51)

    def test_available_backup_depends_on_deployment_and_deadline(self):
        # 主服务已中断。备用服务只对部分部署开放，超过截止时间就无法完成。
        def can_finish(routes, minutes_left):
            delays = {"main": None, "manual": 30, "replica": 2}
            return any(delays[r] is not None and delays[r] <= minutes_left for r in routes)

        deployments = {"A": ["main", "manual"], "B": ["main", "replica"]}
        self.assertEqual({k: can_finish(v, 5) for k, v in deployments.items()},
                         {"A": False, "B": True})
        self.assertTrue(can_finish(deployments["A"], 30))

    def test_checkout_fallback_must_be_usable(self):
        # 只有两个结算入口，用户可手动切换。主通道中断时检查哪些入口仍能付款。
        def available_routes(backup_channel):
            routes = {"default": "main", "backup": backup_channel}
            online = {"main": False, "secondary": True}
            return [route for route, channel in routes.items() if online[channel]]

        self.assertEqual(available_routes("secondary"), ["backup"])
        self.assertEqual(available_routes("main"), [])

    def test_caller_controls_exposure(self):
        # 导出库默认不压缩。压缩分支丢掉末行，检查调用方实际传入的选项。
        def export(rows, compress=False):
            return rows[:-1] if compress else rows

        def scheduled_export(rows):
            return export(rows, compress=True)

        for batch in (["A"], ["A", "B"]):
            with self.subTest(batch=batch):
                self.assertEqual(export(batch), batch)
                self.assertEqual(export(batch, compress=True), batch[:-1])
                self.assertEqual(scheduled_export(batch), batch[:-1])
        self.assertEqual(scheduled_export([]), [])

    def test_rollback_does_not_repair_published_records(self):
        # 导入任务可从原件覆盖本地结果。已发布的下游账目需要单独纠正。
        def import_swapped(rows):
            return {"A": rows["B"], "B": rows["A"]}

        source = {"A": 20, "B": 80}
        importer = import_swapped
        local = importer(source)
        published = local.copy()

        # 恢复正确的导入程序后，已有错误要等重新导入才会消失。
        importer = dict
        self.assertNotEqual(local, source)
        local.update(importer(source))
        self.assertEqual(local, source)
        self.assertEqual(published, {"A": 80, "B": 20})
        self.assertEqual(sum(published.values()), sum(source.values()))
        self.assertEqual([key for key in source if source[key] != published[key]], ["A", "B"])

    def test_display_count_and_exported_content(self):
        # 计数应随筛选更新。刷新能纠正计数，无法找回已导出文件中缺失的行。
        records = ["A", "B", "C"]

        def filter_and_export(use_display_count):
            visible = records[:1]
            count = len(visible)
            visible = records[1:]  # 切换筛选条件，计数还未更新
            exported = visible[:count] if use_display_count else visible.copy()
            return count, len(visible), exported

        self.assertEqual(filter_and_export(False), (1, 2, ["B", "C"]))
        self.assertEqual(filter_and_export(True), (1, 2, ["B"]))
