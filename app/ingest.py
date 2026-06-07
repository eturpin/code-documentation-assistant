import logging
import time
from pathlib import Path

from sqlmodel import Session

from . import gitops
from .chunking import chunk_file, is_indexable
from .config import settings
from .db import Repo, engine, utcnow
from .vectorstore import chunk_count, delete_paths, store_for

log = logging.getLogger("app.ingest")


def repo_dir(repo: Repo) -> Path:
    return settings.data_dir / str(repo.id)


def ingest(repo_id: int) -> None:
    _run(repo_id, _ingest)


def refresh(repo_id: int) -> None:
    _run(repo_id, _refresh)


def _run(repo_id: int, fn) -> None:
    start = time.monotonic()
    with Session(engine) as session:
        repo = session.get(Repo, repo_id)
        try:
            fn(session, repo)
            log.info(
                "%s %s: %s files, %s chunks, %.1fs",
                fn.__name__.lstrip("_"),
                repo.name,
                repo.file_count,
                repo.chunk_count,
                time.monotonic() - start,
            )
        except Exception as e:
            log.exception("%s %s failed", fn.__name__.lstrip("_"), repo.name)
            _update(session, repo, status="error", error=str(e)[:2000])


def _ingest(session: Session, repo: Repo) -> None:
    _update(session, repo, status="cloning", progress="Cloning repository", error="")
    sha = gitops.clone(repo.url, repo_dir(repo))

    root = repo_dir(repo)
    paths = [p for p in gitops.ls_files(root) if is_indexable(p, root / p)]
    docs = _chunk_all(session, repo, root, paths)

    store = store_for(repo.id)
    store.delete_collection()
    store = store_for(repo.id)
    _embed(session, repo, store, docs)

    _update(
        session,
        repo,
        status="ready",
        progress="",
        head_sha=sha,
        file_count=len(paths),
        chunk_count=len(docs),
    )


def _refresh(session: Session, repo: Repo) -> None:
    root = repo_dir(repo)
    if not root.exists():
        _ingest(session, repo)
        return

    _update(session, repo, status="cloning", progress="Pulling latest changes", error="")
    new_sha = gitops.pull(root)
    if new_sha == repo.head_sha:
        _update(session, repo, status="ready", progress="")
        return

    to_index, to_drop = gitops.changed_files(root, repo.head_sha, new_sha)
    paths = [p for p in to_index if is_indexable(p, root / p)]
    docs = _chunk_all(session, repo, root, paths)

    if to_drop:
        delete_paths(repo.id, sorted(to_drop))
    _embed(session, repo, store_for(repo.id), docs)

    all_files = [p for p in gitops.ls_files(root) if is_indexable(p, root / p)]
    _update(
        session,
        repo,
        status="ready",
        progress="",
        head_sha=new_sha,
        file_count=len(all_files),
        chunk_count=chunk_count(repo.id),
    )


def _chunk_all(session: Session, repo: Repo, root: Path, paths: list[str]) -> list:
    _update(session, repo, status="indexing", progress=f"Chunking {len(paths)} files")
    docs = []
    for path in paths:
        try:
            text = (root / path).read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        docs.extend(chunk_file(path, text))
    return docs


def _embed(session: Session, repo: Repo, store, docs: list) -> None:
    batch = settings.embed_batch_size
    for i in range(0, len(docs), batch):
        store.add_documents(docs[i : i + batch])
        _update(session, repo, progress=f"Embedding chunks {min(i + batch, len(docs))}/{len(docs)}")


def _update(session: Session, repo: Repo, **fields) -> None:
    for key, value in fields.items():
        setattr(repo, key, value)
    repo.updated_at = utcnow()
    session.add(repo)
    session.commit()
    session.refresh(repo)
