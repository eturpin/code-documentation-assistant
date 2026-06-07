import os
import shutil
import subprocess
from pathlib import Path

from .config import settings


class GitError(Exception):
    pass


def _git(args: list[str], cwd: Path | None = None) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=settings.git_timeout_seconds,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
    )
    if result.returncode != 0:
        raise GitError(result.stderr.strip() or f"git {args[0]} failed")
    return result.stdout.strip()


def clone(url: str, dest: Path) -> str:
    if dest.exists():
        shutil.rmtree(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    _git(["clone", "--single-branch", url, str(dest)])
    return head_sha(dest)


def head_sha(repo_dir: Path) -> str:
    return _git(["rev-parse", "HEAD"], cwd=repo_dir)


def pull(repo_dir: Path) -> str:
    _git(["pull", "--ff-only"], cwd=repo_dir)
    return head_sha(repo_dir)


def ls_files(repo_dir: Path) -> list[str]:
    out = _git(["ls-files"], cwd=repo_dir)
    return out.splitlines() if out else []


def changed_files(repo_dir: Path, old_sha: str, new_sha: str) -> tuple[set[str], set[str]]:
    """Paths to (re)index and paths whose chunks must be dropped."""
    upsert, drop = set(), set()
    out = _git(["diff", "--name-status", old_sha, new_sha], cwd=repo_dir)
    for line in out.splitlines():
        parts = line.split("\t")
        status = parts[0][0]
        if status == "R":
            drop.add(parts[1])
            upsert.add(parts[2])
        elif status == "D":
            drop.add(parts[1])
        else:
            upsert.add(parts[1])
    return upsert, drop | upsert
