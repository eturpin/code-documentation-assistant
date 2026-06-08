import json
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlmodel import Session, select

from .. import gitops
from ..db import Chat, Message, Repo, engine
from ..ingest import repo_dir

router = APIRouter()
web_dir = Path(__file__).parent.parent.parent / "web"


def render_page(filename: str, data: dict) -> HTMLResponse:
    """Serve an HTML shell with its initial data inlined, so the client renders on first
    paint instead of fetching after load (no flash, complete view-transition snapshots).
    The shell carries an explicit <!--BOOTSTRAP--> sentinel inside its bootstrap <script>;
    we only swap the data in. Escaping every '<' to \\u003c neutralizes </script>, <!-- and
    <script> so untrusted repo content can't break out (a JSON script element is read as raw
    text, so this must NOT be HTML-entity escaping — JSON.parse would choke on &lt;)."""
    html = (web_dir / filename).read_text()
    blob = json.dumps(data).replace("<", "\\u003c")
    return HTMLResponse(html.replace("<!--BOOTSTRAP-->", blob))


def _repo_dict(repo: Repo) -> dict:
    return {
        "id": repo.id,
        "name": repo.name,
        "url": repo.url,
        "head_sha": repo.head_sha,
        "status": repo.status,
        "file_count": repo.file_count,
        "chunk_count": repo.chunk_count,
    }


@router.get("/")
def landing():
    with Session(engine) as session:
        repos = session.exec(select(Repo).order_by(Repo.created_at.desc())).all()
        return render_page("index.html", {"repos": [_repo_dict(r) for r in repos]})


@router.get("/chat/{repo_id}")
@router.get("/chat/{repo_id}/{chat_id}")
def chat_page(repo_id: int, chat_id: int | None = None):
    with Session(engine) as session:
        repo = session.get(Repo, repo_id)
        if repo is None:
            return RedirectResponse("/")
        chats = session.exec(
            select(Chat).where(Chat.repo_id == repo_id).order_by(Chat.created_at.desc())
        ).all()
        messages = []
        if chat_id is not None:
            messages = session.exec(
                select(Message).where(Message.chat_id == chat_id).order_by(Message.created_at)
            ).all()
    try:
        files = gitops.ls_files(repo_dir(repo))
    except gitops.GitError:
        files = []
    return render_page(
        "chat.html",
        {
            "repo": _repo_dict(repo),
            "chatId": chat_id,
            "chats": [{"id": c.id, "title": c.title} for c in chats],
            "messages": [{"role": m.role, "content": m.content, "events": m.events} for m in messages],
            "files": files,
        },
    )
