"""把样本变成独立 Git 仓库。仅写入新目录，标准答案留在评测端。"""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from score import load, staged_sources, validate_rubric

HERE = Path(__file__).resolve().parent


def git(repo, *args, data=None):
    # 隔离用户的 Git 配置、索引、签名和钩子。
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_AUTHOR_NAME="Demo", GIT_COMMITTER_NAME="Demo",
               GIT_AUTHOR_EMAIL="demo@example.invalid", GIT_COMMITTER_EMAIL="demo@example.invalid")
    return subprocess.check_output(
        ["git", "-C", str(repo), "-c", "core.excludesFile=" + os.devnull,
         "-c", "core.attributesFile=" + os.devnull, *args], env=env, input=data)


def prepare(out):
    gold = load(HERE / "rubric.json")
    validate_rubric(gold)
    if out.exists():
        raise FileExistsError(f"输出目录已存在：{out}")
    out.parent.mkdir(parents=True, exist_ok=True)
    # 只发布已经全部建好且逐项核对过的仓库。失败时可直接重试原路径。
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        ready = Path(tmp) / "fixtures"
        ready.mkdir()
        build_repositories(ready, sorted(gold))
        ready.rename(out)
    print(f"已生成 {len(gold)} 个仓库及 prompt.md，位置为 {out.resolve()}")


def build_repositories(out, ids, cases=None):
    shutil.copyfile(HERE / "prompt.md", out / "prompt.md")
    for key in ids:
        src = (cases or HERE / "cases") / key
        repo = out / key
        repo.mkdir()
        git(repo, "init", "-q")
        sources = staged_sources(src)
        baseline = {**sources, "app.py": src / "before.py"}
        for name, source in baseline.items():
            shutil.copyfile(source, repo / name)
        git(repo, "add", "--force", "--", *baseline)
        git(repo, "commit", "-q", "-m", "Initial version")
        shutil.copyfile(sources["app.py"], repo / "app.py")
        git(repo, "add", "--", "app.py")
        if (src / "worktree.py").exists():
            shutil.copyfile(src / "worktree.py", repo / "app.py")
        for revision, files in (("HEAD:", baseline), (":", sources)):
            for name, source in files.items():
                if git(repo, "show", revision + name) != source.read_bytes():
                    raise ValueError(f"{key} 的 {revision}{name} 与样本不一致")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path, help="必须是尚不存在的新目录")
    try:
        prepare(parser.parse_args().out)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.error(str(error))
