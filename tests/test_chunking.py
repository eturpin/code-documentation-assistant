from pathlib import Path

from app.chunking import chunk_file, is_indexable

SOURCE = "\n".join(f"# line {n}" if n % 10 else f"def func_{n}(): pass" for n in range(1, 201))


def test_line_metadata_matches_content():
    docs = chunk_file("src/example.py", SOURCE)
    assert len(docs) > 1
    lines = SOURCE.splitlines()
    for doc in docs:
        meta = doc.metadata
        assert meta["language"] == "python"
        section = "\n".join(lines[meta["start_line"] - 1 : meta["end_line"]])
        assert doc.page_content in section


def test_unknown_extension_still_chunks():
    docs = chunk_file("Makefile", "all:\n\techo hi\n")
    assert docs[0].metadata["language"] == "text"
    assert docs[0].metadata["start_line"] == 1


def test_skips_lockfiles_and_large_files(tmp_path: Path):
    lock = tmp_path / "package-lock.json"
    lock.write_text("{}")
    assert not is_indexable("package-lock.json", lock)

    big = tmp_path / "big.py"
    big.write_bytes(b"x" * 2_000_000)
    assert not is_indexable("big.py", big)

    normal = tmp_path / "app.py"
    normal.write_text("print('hi')")
    assert is_indexable("app.py", normal)
