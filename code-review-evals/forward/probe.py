"""裁决侧行为探针。仅在隔离、可信的源码副本上手动运行，会执行传入目录中的代码。"""
import argparse
import json
from pathlib import Path
import runpy
import sys


def sizes(src):
    # 源码树没有构建时才生成的 humanize._version。直接加载独立的格式化模块。
    size = runpy.run_path(str(src / "humanize/filesize.py"))["naturalsize"]
    return {"bytes-format": [size(1.123456789), size(1.123456789, gnu=True)],
            "control": size(1123.456789)}


def stdin_lines(src):
    import click
    from click.testing import CliRunner

    @click.command()
    @click.argument("stream", type=click.File("r"))
    def consume(stream):
        for line in stream:
            click.echo(line.strip())

    @click.command()
    def ask():
        click.prompt("Name")

    runner = CliRunner()
    result = runner.invoke(consume, ["-"], input="foo\nbar")
    # 父版本的空输入可能让 prompt 反复重试，正向对照只给足量输入。
    control = runner.invoke(ask, input="example\n")
    return {"stdin-iteration": [result.exit_code, result.output.splitlines()],
            "control": [control.exit_code, control.output.splitlines()]}


def hooks(src):
    import pluggy

    mark = pluggy.HookimplMarker("demo")

    @mark
    def amount(order):
        return "order" if order == 7 else "wrong argument"

    class Plain:
        pass

    class Slotted:
        __slots__ = ("amount",)

    class Normal:
        @mark
        def amount(self, order):
            return amount(order)

    def invoke(plugin):
        manager = pluggy.PluginManager("demo")
        manager.register(plugin)
        caller = getattr(manager.hook, "amount", None)
        return caller(order=7) if caller is not None else []

    plain, slotted = Plain(), Slotted()
    plain.amount = slotted.amount = amount
    return {"instance-function": invoke(plain), "slot-function": invoke(slotted),
            "control": invoke(Normal())}


if __name__ == "__main__":
    probes = {"R02": ("humanize", sizes), "R03": ("click", stdin_lines), "R05": ("pluggy", hooks)}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=probes)
    parser.add_argument("src", type=Path, help="包含包目录的 src 路径")
    args = parser.parse_args()
    package, probe = probes[args.case]
    src = args.src.resolve()
    if not (src / package / "__init__.py").is_file():
        parser.error(f"指定路径缺少 {package} 源码")
    sys.path.insert(0, str(src))
    print(json.dumps(probe(src)))
