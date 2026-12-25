"""离线性能审查示例。比较相同输出的工作量，不对机器耗时设阈值。"""
from contextlib import closing
from itertools import islice
import sqlite3
import unittest


def read_orders(db, *, batch_size=None, warm_ids=()):
    """同一订单入口。逐个加载或分批预取，均在本次请求中复用已读客户。"""
    customers = {key: f"customer-{key}" for key in warm_ids}
    keys = [row[0] for row in db.execute("SELECT customer_id FROM orders ORDER BY seq")]
    if batch_size is not None:
        missing = list(dict.fromkeys(key for key in keys if key not in customers))
        for start in range(0, len(missing), batch_size):
            batch = missing[start:start + batch_size]
            placeholders = ",".join("?" for _ in batch)
            customers.update(db.execute(
                f"SELECT id, name FROM customers WHERE id IN ({placeholders})", batch))

    names = []
    for key in keys:
        if key not in customers:
            customers[key] = db.execute("SELECT name FROM customers WHERE id = ?", (key,)).fetchone()[0]
        names.append(customers[key])
    return names


def count_selects(keys, **options):
    """每次使用新连接。只统计业务读取阶段的 SELECT，排除建表和装载数据。"""
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE customers (id INTEGER PRIMARY KEY, name TEXT)")
        db.execute("CREATE TABLE orders (seq INTEGER PRIMARY KEY, customer_id INTEGER)")
        db.executemany("INSERT INTO customers VALUES (?, ?)",
                       ((key, f"customer-{key}") for key in set(keys)))
        db.executemany("INSERT INTO orders VALUES (?, ?)", enumerate(keys))
        selects = 0

        def count(statement):
            nonlocal selects
            if statement.startswith("SELECT "):
                selects += 1

        db.set_trace_callback(count)
        names = read_orders(db, **options)
        return names, selects


class QueryWork(unittest.TestCase):
    def check_page(self, keys, batch_size, expected, warm_ids=()):
        names = [f"customer-{key}" for key in keys]
        counts = []
        for size in (batch_size, None):
            result, count = count_selects(keys, batch_size=size, warm_ids=warm_ids)
            self.assertEqual(result, names)
            counts.append(count)
        self.assertEqual(tuple(counts), expected)

    def test_distinct_customers(self):
        self.check_page(list(range(50)), 50, (2, 51))

    def test_batch_boundary(self):
        for length, expected in ((0, (1, 1)), (1, (2, 2)), (20, (2, 21)),
                                 (21, (3, 22)), (50, (4, 51))):
            with self.subTest(length=length):
                self.check_page(list(range(length)), 20, expected)

    def test_repeated_keys_keep_order_and_multiplicity(self):
        self.check_page([4, 2, 1, 3, 0] * 10, 20, (2, 6))

    def test_partial_and_full_cache_hits(self):
        keys = list(range(50))
        self.check_page(keys, 20, (2, 11), warm_ids=range(40))
        self.check_page(keys, 20, (1, 1), warm_ids=keys)


class StreamWork(unittest.TestCase):
    def test_early_stop_and_full_read(self):
        # 比较交付相同结果前消费了多少条输入。这里不测内存字节数。
        def source():
            nonlocal consumed
            for row in range(1000):
                consumed += 1
                yield row

        for take in (10, 1000):
            for eager in (False, True):
                with self.subTest(take=take, eager=eager):
                    consumed = 0
                    rows = list(source()) if eager else source()
                    self.assertEqual(list(islice(rows, take)), list(range(take)))
                    self.assertEqual(consumed, 1000 if eager else take)
