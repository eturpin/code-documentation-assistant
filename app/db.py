from datetime import datetime, timezone

from pgvector.sqlalchemy import Vector
from sqlalchemy import JSON, Column, Computed
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlmodel import Field, Session, SQLModel, create_engine

from .config import settings

EMBEDDING_DIM = 4096
FTS_CONFIG = "english"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Repo(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    url: str = Field(unique=True)
    name: str
    head_sha: str = ""
    status: str = "queued"  # queued | cloning | indexing | ready | error
    progress: str = ""
    error: str = ""
    file_count: int = 0
    chunk_count: int = 0
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class Chat(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    repo_id: int = Field(foreign_key="repo.id", index=True)
    title: str = "New chat"
    created_at: datetime = Field(default_factory=utcnow)


class Message(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    chat_id: int = Field(foreign_key="chat.id", index=True)
    role: str  # user | assistant
    content: str
    events: list = Field(default_factory=list, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=utcnow)


class Chunk(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    repo_id: int = Field(foreign_key="repo.id", ondelete="CASCADE", index=True)
    path: str = Field(index=True)
    language: str
    start_line: int
    end_line: int
    content: str
    embedding: list[float] = Field(sa_column=Column(Vector(EMBEDDING_DIM)))
    tsv: str | None = Field(
        default=None,
        sa_column=Column(
            TSVECTOR, Computed(f"to_tsvector('{FTS_CONFIG}', content)", persisted=True)
        ),
    )


engine = create_engine(settings.database_url)


def init_db() -> None:
    from alembic import command
    from alembic.config import Config

    command.upgrade(Config("alembic.ini"), "head")


def get_session():
    with Session(engine) as session:
        yield session
