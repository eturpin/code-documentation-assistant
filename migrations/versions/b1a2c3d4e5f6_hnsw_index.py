"""reduce embedding dim and add HNSW index

Drops the 4096-dim vectors (over pgvector's 2000-dim index cap), narrows the column to a
truncated, indexable dimension, and adds an HNSW cosine index. Repos must be re-ingested.

Revision ID: b1a2c3d4e5f6
Revises: 79c34c2b7967
"""

from alembic import op

revision = "b1a2c3d4e5f6"
down_revision = "79c34c2b7967"
branch_labels = None
depends_on = None

DIM = 1536  # must match settings.embedding_dim


def upgrade() -> None:
    # Vectors are model/dim-specific; clear them so repos get re-ingested at the new dim.
    op.execute("DELETE FROM chunk")
    op.execute(f"ALTER TABLE chunk ALTER COLUMN embedding TYPE vector({DIM})")
    op.create_index(
        "ix_chunk_embedding",
        "chunk",
        ["embedding"],
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )


def downgrade() -> None:
    op.drop_index("ix_chunk_embedding", table_name="chunk")
    op.execute("ALTER TABLE chunk ALTER COLUMN embedding TYPE vector(4096)")
