import asyncio
import json
import shutil

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel
from sqlmodel import Session, delete, select
from sse_starlette.sse import EventSourceResponse

from .. import gitops
from ..db import Chat, Message, Repo, engine, get_session
from ..ingest import ingest, refresh, repo_dir

router = APIRouter(prefix="/api/repos")


class RepoIn(BaseModel):
    url: str


def normalize_url(url: str) -> str:
    url = url.strip().rstrip("/")
    if url.endswith(".git"):
        url = url[:-4]
    if not url.startswith("https://"):
        raise HTTPException(422, "Only https:// repository URLs are supported")
    return url


@router.post("")
def create_repo(body: RepoIn, tasks: BackgroundTasks, session: Session = Depends(get_session)):
    url = normalize_url(body.url)
    repo = session.exec(select(Repo).where(Repo.url == url)).first()
    if repo is None:
        name = "/".join(url.split("/")[-2:])
        repo = Repo(url=url, name=name)
        session.add(repo)
        session.commit()
        session.refresh(repo)
        tasks.add_task(ingest, repo.id)
    elif repo.status == "error":
        repo.status = "queued"
        session.add(repo)
        session.commit()
        session.refresh(repo)
        tasks.add_task(ingest, repo.id)
    return repo


@router.get("")
def list_repos(session: Session = Depends(get_session)):
    return session.exec(select(Repo).order_by(Repo.created_at.desc())).all()


@router.get("/{repo_id}")
def get_repo(repo_id: int, session: Session = Depends(get_session)):
    repo = session.get(Repo, repo_id)
    if repo is None:
        raise HTTPException(404, "Repository not found")
    return repo


@router.get("/{repo_id}/files")
def repo_files(repo_id: int, session: Session = Depends(get_session)):
    repo = session.get(Repo, repo_id)
    if repo is None:
        raise HTTPException(404, "Repository not found")
    try:
        return gitops.ls_files(repo_dir(repo))
    except gitops.GitError:
        return []


@router.post("/{repo_id}/refresh")
def refresh_repo(repo_id: int, tasks: BackgroundTasks, session: Session = Depends(get_session)):
    repo = session.get(Repo, repo_id)
    if repo is None:
        raise HTTPException(404, "Repository not found")
    if repo.status not in ("ready", "error"):
        raise HTTPException(409, "Ingestion already in progress")
    repo.status = "queued"
    session.add(repo)
    session.commit()
    session.refresh(repo)
    tasks.add_task(refresh, repo.id)
    return repo


@router.delete("/{repo_id}")
def delete_repo(repo_id: int, session: Session = Depends(get_session)):
    repo = session.get(Repo, repo_id)
    if repo is None:
        raise HTTPException(404, "Repository not found")
    chat_ids = select(Chat.id).where(Chat.repo_id == repo_id)
    session.exec(delete(Message).where(Message.chat_id.in_(chat_ids)))
    session.exec(delete(Chat).where(Chat.repo_id == repo_id))
    shutil.rmtree(repo_dir(repo), ignore_errors=True)
    session.delete(repo)  # chunks cascade via FK
    session.commit()
    return {"ok": True}


@router.get("/{repo_id}/events")
async def repo_events(repo_id: int):
    async def generate():
        last = None
        while True:
            with Session(engine) as session:
                repo = session.get(Repo, repo_id)
            if repo is None:
                yield {"event": "error", "data": json.dumps({"error": "Repository not found"})}
                return
            state = (repo.status, repo.progress, repo.error)
            if state != last:
                last = state
                yield {
                    "event": "status",
                    "data": json.dumps(
                        {"status": repo.status, "progress": repo.progress, "error": repo.error}
                    ),
                }
            if repo.status in ("ready", "error"):
                return
            await asyncio.sleep(0.4)

    return EventSourceResponse(generate())
