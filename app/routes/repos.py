import asyncio
import json

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel
from sqlmodel import Session, select
from sse_starlette.sse import EventSourceResponse

from ..db import Repo, engine, get_session
from ..ingest import ingest, refresh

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
