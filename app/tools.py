import os
import subprocess
from pathlib import Path

from langchain_core.tools import tool

from . import gitops
from .vectorstore import store_for

MAX_OUTPUT_CHARS = 8_000
MAX_READ_LINES = 400


def safe_path(root: Path, path: str) -> Path:
    target = (root.resolve() / path).resolve()
    if not target.is_relative_to(root.resolve()):
        raise ValueError(f"{path} is outside the repository")
    return target


def _truncate(text: str) -> str:
    if len(text) <= MAX_OUTPUT_CHARS:
        return text
    return text[:MAX_OUTPUT_CHARS] + "\n... [output truncated]"


def make_tools(repo_id: int, root: Path) -> list:
    @tool
    def semantic_search(query: str, path_prefix: str = "", k: int = 8) -> str:
        """Search the codebase by meaning (vector search over code and doc chunks).

        Best for "where/how is X done" questions. Set path_prefix (e.g. 'src/') to
        narrow to a directory; raise k (max 20) to broaden."""
        filter = {"path": {"$like": f"{path_prefix}%"}} if path_prefix else None
        results = store_for(repo_id).similarity_search(query, k=min(k, 20), filter=filter)
        if not results:
            return "No results."
        parts = [
            f"=== {d.metadata['path']}:{d.metadata['start_line']}-{d.metadata['end_line']} ===\n"
            f"{d.page_content}"
            for d in results
        ]
        return _truncate("\n\n".join(parts))

    @tool
    def grep(pattern: str, glob: str = "") -> str:
        """Search file contents with a regex (ripgrep). Returns path:line:text matches.

        Best for exact identifiers, strings, or signatures. Optional glob like '*.py'."""
        cmd = [
            "rg",
            "--no-heading",
            "--line-number",
            "--max-count",
            "20",
            "--max-columns",
            "250",
            "-e",
            pattern,
        ]
        if glob:
            cmd += ["--glob", glob]
        result = subprocess.run(
            cmd,
            cwd=root,
            capture_output=True,
            text=True,
            timeout=10,
            env={**os.environ, "RIPGREP_CONFIG_PATH": ""},
        )
        if result.returncode == 1:
            return "No matches."
        if result.returncode != 0:
            return f"grep error: {result.stderr.strip()[:500]}"
        return _truncate(result.stdout)

    @tool
    def read_file(path: str, start_line: int = 1, end_line: int = 0) -> str:
        """Read part of a file (1-based, inclusive line range, max 400 lines).

        Omit end_line to read 200 lines from start_line. Use after search to see
        full context around a match."""
        target = safe_path(root, path)
        if not target.is_file():
            return f"{path} does not exist."
        lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
        start = max(start_line, 1)
        if end_line < start:
            end_line = start + 199
        end = min(end_line, start + MAX_READ_LINES - 1, len(lines))
        body = "\n".join(f"{n}: {line}" for n, line in enumerate(lines[start - 1 : end], start))
        return _truncate(f"{path} (lines {start}-{end} of {len(lines)})\n{body}")

    @tool
    def list_files(subdir: str = "") -> str:
        """List the repository's tracked files, optionally under a subdirectory."""
        safe_path(root, subdir)
        files = [f for f in gitops.ls_files(root) if f.startswith(subdir)]
        shown = files[:500]
        suffix = f"\n... [{len(files) - 500} more]" if len(files) > 500 else ""
        return _truncate("\n".join(shown) + suffix) if files else "No files found."

    return [semantic_search, grep, read_file, list_files]
