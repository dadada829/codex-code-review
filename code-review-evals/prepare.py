"""把样本变成独立 Git 仓库。仅写入新目录，标准答案留在评测端。"""
import argparse
import os
from pathlib import Path
import shutil
import subprocess

from score import load, staged_sources, validate_rubric

HERE = Path(__file__).resolve().parent


def git(repo, *args):
    # 隔离用户的 Git 配置、索引、签名和钩子。
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_AUTHOR_NAME="Demo", GIT_COMMITTER_NAME="Demo",
               GIT_AUTHOR_EMAIL="demo@example.invalid", GIT_COMMITTER_EMAIL="demo@example.invalid")
    subprocess.run(["git", "-C", str(repo), *args], env=env, check=True)


def prepare(out):
    ids = sorted(p.name for p in (HERE / "cases").iterdir() if p.is_dir())
    gold = load(HERE / "rubric.json")
    validate_rubric(gold)
    if not ids or set(ids) != set(gold):
        raise ValueError("样本目录与标注编号不一致")
    out.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(HERE / "prompt.md", out / "prompt.md")
    for key in ids:
        src = HERE / "cases" / key
        repo = out / key
        repo.mkdir()
        git(repo, "init", "-q")
        sources = staged_sources(src)
        for name, source in sources.items():
            if name != "app.py":
                shutil.copyfile(source, repo / name)
        shutil.copyfile(src / "before.py", repo / "app.py")
        git(repo, "add", "--", ".")
        git(repo, "commit", "-q", "-m", "Initial version")
        shutil.copyfile(sources["app.py"], repo / "app.py")
        git(repo, "add", "--", "app.py")
        if (src / "worktree.py").exists():
            shutil.copyfile(src / "worktree.py", repo / "app.py")
    print(f"已生成 {len(ids)} 个仓库及 prompt.md，位置为 {out.resolve()}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path, help="必须是尚不存在的新目录")
    prepare(parser.parse_args().out)
