from langchain_postgres import PGVector
from sqlalchemy import text

from .db import engine
from .llm import embeddings


def store_for(repo_id: int) -> PGVector:
    return PGVector(
        embeddings=embeddings(),
        collection_name=f"repo-{repo_id}",
        connection=engine,
        use_jsonb=True,
    )


def chunk_count(repo_id: int) -> int:
    with engine.connect() as conn:
        return conn.execute(
            text("""
                SELECT count(*) FROM langchain_pg_embedding e
                JOIN langchain_pg_collection c ON e.collection_id = c.uuid
                WHERE c.name = :collection
            """),
            {"collection": f"repo-{repo_id}"},
        ).scalar_one()


def delete_paths(repo_id: int, paths: list[str]) -> None:
    with engine.begin() as conn:
        conn.execute(
            text("""
                DELETE FROM langchain_pg_embedding e
                USING langchain_pg_collection c
                WHERE e.collection_id = c.uuid
                  AND c.name = :collection
                  AND e.cmetadata->>'path' = ANY(:paths)
            """),
            {"collection": f"repo-{repo_id}", "paths": paths},
        )
