# 分页核对提交树

仅 `repository` 支持分页。能在子进程内解析完整 JSON 时，优先一次收集，按模块汇总路径并按需读取。终端可能截断清单时，替换 `SKILL_DIR` 和 `REPO`，用第一条命令开始分页。后续将 `NEXT_CURSOR` 替换为上一页的 `page.next_cursor`，重复第二条命令，不再传 `--head`。

```text
python "SKILL_DIR/scripts/collect_changes.py" --repo "REPO" --scope repository --page-size 25
python "SKILL_DIR/scripts/collect_changes.py" --repo "REPO" --scope repository --page-size 25 --cursor "NEXT_CURSOR"
```

1. 用户指定版本时，首次加 `--head REV`。保存首个完整响应的 `head` 和 `page.total`。每页核对两者一致，且 `page.offset` 等于此前累计取得的条目数。计数用路径筛选前的 `changes` 长度。发现不一致时暂停拼接，按首个提交 ID 重新收集。
2. 汇总各页的警告。某页被截断时，丢弃不完整响应并减小 `--page-size`。首页用原版本重试，后续页用原游标重试。不要用页码推算位置。无法继续时报告已取得的条数、总数和未核实范围。
3. 仅当 `page.next_cursor` 为 `null` 且累计条数等于总数时，清单才完整。分页边界不限制调用链，跨页证据仍按同一提交的对象读取。

分页只限制单次输出的条目数，每页都会读取该提交的完整树。按模块记录实际审读进度，避免把收齐清单当作审读完成。
