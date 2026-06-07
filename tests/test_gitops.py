import subprocess
from pathlib import Path

from app.gitops import changed_files, head_sha


def run(args, cwd):
    subprocess.run(args, cwd=cwd, check=True, capture_output=True)


def make_repo(path: Path) -> Path:
    run(["git", "init", "-q"], path)
    run(
        [
            "git",
            "-c",
            "user.email=t@t",
            "-c",
            "user.name=t",
            "commit",
            "-q",
            "--allow-empty",
            "-m",
            "init",
        ],
        path,
    )
    return path


def commit_all(path: Path):
    run(["git", "add", "-A"], path)
    run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "change"], path)


def test_changed_files_covers_modify_add_delete_rename(tmp_path: Path):
    repo = make_repo(tmp_path)
    (repo / "kept.py").write_text("a = 1")
    (repo / "deleted.py").write_text("b = 2")
    (repo / "renamed.py").write_text("c = 3\n" * 20)
    commit_all(repo)
    old = head_sha(repo)

    (repo / "kept.py").write_text("a = 99")
    (repo / "deleted.py").unlink()
    (repo / "renamed.py").rename(repo / "moved.py")
    (repo / "new.py").write_text("d = 4")
    commit_all(repo)
    new = head_sha(repo)

    to_index, to_drop = changed_files(repo, old, new)
    assert to_index == {"kept.py", "moved.py", "new.py"}
    assert to_drop == {"kept.py", "deleted.py", "renamed.py", "moved.py", "new.py"}
