from pathlib import Path

import pytest

from app.tools import safe_path


def test_normal_paths_allowed(tmp_path: Path):
    (tmp_path / "src").mkdir()
    assert safe_path(tmp_path, "src/main.py") == tmp_path.resolve() / "src/main.py"


def test_traversal_blocked(tmp_path: Path):
    with pytest.raises(ValueError):
        safe_path(tmp_path, "../../etc/passwd")
    with pytest.raises(ValueError):
        safe_path(tmp_path, "/etc/passwd")


def test_symlink_escape_blocked(tmp_path: Path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "evil").symlink_to("/etc")
    with pytest.raises(ValueError):
        safe_path(root, "evil/passwd")
