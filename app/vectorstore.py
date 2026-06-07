from langchain_core.documents import Document
from sqlalchemy import delete, func, select
from sqlmodel import Session

from .db import FTS_CONFIG, Chunk, engine
from .llm import embeddings

RRF_K = 60  # reciprocal-rank-fusion constant; dampens the weight of top ranks
CANDIDATES = 40  # per-method pool size before fusion


def add_chunks(repo_id: int, docs: list[Document]) -> None:
    vectors = embeddings().embed_documents([d.page_content for d in docs])
    with Session(engine) as session:
        for doc, vector in zip(docs, vectors):
            session.add(
                Chunk(
                    repo_id=repo_id,
                    content=doc.page_content,
                    embedding=vector,
                    path=doc.metadata["path"],
                    language=doc.metadata["language"],
                    start_line=doc.metadata["start_line"],
                    end_line=doc.metadata["end_line"],
                )
            )
        session.commit()


def delete_paths(repo_id: int, paths: list[str]) -> None:
    with Session(engine) as session:
        session.exec(delete(Chunk).where(Chunk.repo_id == repo_id, Chunk.path.in_(paths)))
        session.commit()


def clear(repo_id: int) -> None:
    with Session(engine) as session:
        session.exec(delete(Chunk).where(Chunk.repo_id == repo_id))
        session.commit()


def chunk_count(repo_id: int) -> int:
    with Session(engine) as session:
        return session.scalar(select(func.count()).where(Chunk.repo_id == repo_id))


def format_chunks(chunks: list[Chunk]) -> str:
    return "\n\n".join(
        f"=== {c.path}:{c.start_line}-{c.end_line} ===\n{c.content}" for c in chunks
    )


def search(repo_id: int, query: str, k: int = 8, path_prefix: str = "") -> list[Chunk]:
    """Hybrid search: fuse vector similarity and full-text rankings via RRF."""
    qvec = embeddings().embed_query(query)
    tsquery = func.websearch_to_tsquery(FTS_CONFIG, query)
    distance = Chunk.embedding.cosine_distance(qvec)
    lexical = func.ts_rank(Chunk.tsv, tsquery)

    scope = [Chunk.repo_id == repo_id]
    if path_prefix:
        scope.append(Chunk.path.like(f"{path_prefix}%"))

    vec = (
        select(Chunk.id, func.row_number().over(order_by=distance).label("rank"))
        .where(*scope)
        .order_by(distance)
        .limit(CANDIDATES)
        .cte("vec")
    )
    lex = (
        select(Chunk.id, func.row_number().over(order_by=lexical.desc()).label("rank"))
        .where(*scope, Chunk.tsv.op("@@")(tsquery))
        .order_by(lexical.desc())
        .limit(CANDIDATES)
        .cte("lex")
    )
    score = func.coalesce(1.0 / (RRF_K + vec.c.rank), 0.0) + func.coalesce(
        1.0 / (RRF_K + lex.c.rank), 0.0
    )
    fused = (
        select(func.coalesce(vec.c.id, lex.c.id).label("id"), score.label("score"))
        .select_from(vec.join(lex, vec.c.id == lex.c.id, full=True))
        .order_by(score.desc())
        .limit(k)
        .subquery()
    )

    with Session(engine, expire_on_commit=False) as session:
        return session.scalars(
            select(Chunk).join(fused, Chunk.id == fused.c.id).order_by(fused.c.score.desc())
        ).all()
