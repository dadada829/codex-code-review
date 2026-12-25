"""架构与可维护性教学示例。用公开行为区分契约破坏、迁移保护和有意的规则差异。"""
import unittest


def old_event(cents):
    return {"total_cents": cents}


def new_event(cents):
    return {"amount_cents": cents}


def old_reader(event):
    return event["total_cents"]


def new_reader(event):
    return event["amount_cents"]


def compatible_reader(event):
    # 过渡期优先读新字段，合法的零金额也必须保留。缺少两种字段时仍报错。
    if "amount_cents" in event:
        return new_reader(event)
    return old_reader(event)


class ArchitectureExamples(unittest.TestCase):
    def test_mixed_versions(self):
        # 两端独立发布，约定升级期间旧消费者仍要能处理生产者发送的事件。
        self.assertEqual(old_reader(old_event(250)), 250)
        self.assertEqual(new_reader(new_event(250)), 250)
        with self.assertRaises(KeyError):
            old_reader(new_event(250))
        with self.assertRaises(KeyError):
            new_reader(old_event(250))

    def test_consumer_first_and_historical_replay(self):
        # 先完成兼容读取端的部署，再改变写入格式。回放仍需读取旧记录。
        history = [old_event(250), old_event(0)]
        self.assertEqual(list(map(compatible_reader, history)), [250, 0])
        events = history + [new_event(300), new_event(0)]
        self.assertEqual(list(map(compatible_reader, events)), [250, 0, 300, 0])
        # 回滚写入端不会重写已有的新版消息，回滚读取端前仍要检查队列。
        with self.assertRaises(KeyError):
            old_reader(events[2])
        with self.assertRaises(KeyError):
            compatible_reader({})

    def test_snapshot_ownership(self):
        # 契约要求读取结果是独立快照。外层字典的复制仍会共享可变明细。
        def exercise(read):
            order = {"items": ["A"]}
            view = read(order)
            self.assertEqual(view["items"], ["A"])
            view["items"].append("B")
            return order["items"]

        self.assertEqual(exercise(lambda order: dict(order)), ["A", "B"])
        self.assertEqual(exercise(lambda order: {"items": list(order["items"])}), ["A"])


def free_shipping(cents):
    return cents >= 10000


def checkout_after_edit(cents):
    return cents > 10000


class MaintainabilityExamples(unittest.TestCase):
    def test_same_rule_diverges_only_at_threshold(self):
        # 购物车和结算均使用相同的实付金额，满 100 元应免运费。
        for cents, expected, actual_after_edit in (
                (9999, False, False), (10000, True, False), (10001, True, True)):
            with self.subTest(cents=cents):
                self.assertEqual(free_shipping(cents), expected)
                self.assertEqual(checkout_after_edit(cents), actual_after_edit)

    def test_distinct_price_bases_are_intentional(self):
        # 购物车按优惠前金额估算，结算按实付金额计算。两个入口都遵守同一个门槛。
        subtotal, discount = 10500, 1000
        self.assertTrue(free_shipping(subtotal))
        self.assertFalse(free_shipping(subtotal - discount))

    def test_optional_setting_does_not_depend_on_previous_request(self):
        # 每次请求都应从默认格式开始。只测试单次请求看不到共享状态的影响。
        def render_with_shared_default(formats):
            current = "text"
            results = []
            for requested in formats:
                if requested is not None:
                    current = requested
                results.append(current)
            return results

        def render_each(formats):
            return [requested if requested is not None else "text" for requested in formats]

        self.assertEqual(render_with_shared_default([None]), ["text"])
        self.assertEqual(render_with_shared_default(["html", None]), ["html", "html"])
        self.assertEqual(render_each(["html", None]), ["html", "text"])
