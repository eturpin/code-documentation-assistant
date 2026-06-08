from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env")

    dev: bool = False  # disables static-asset caching so module edits show up immediately
    database_url: str = "postgresql+psycopg://app:app@localhost:5433/codedocs"
    llm_model: str = "ollama:qwen3.6-27b-128k:latest"
    embedding_model: str = "ollama:qwen3-embedding:latest"
    ollama_base_url: str = "http://localhost:11434"
    # OpenAI-compatible endpoint for the chat model (e.g. OpenRouter). Named LLM_* rather
    # than OPENAI_* so a stray OPENAI_API_KEY in the shell can't shadow the .env value.
    llm_base_url: str | None = None
    llm_api_key: str | None = None
    # Embeddings can use a different OpenAI-compatible endpoint; fall back to the chat one.
    embedding_base_url: str | None = None
    embedding_api_key: str | None = None
    context_tokens: int | None = None  # override auto-detected window; also sets Ollama num_ctx
    summarize_at_fraction: float = 0.7  # summarize once context reaches this share of the window
    keep_recent_messages: int = 8  # recent messages kept verbatim when summarizing
    data_dir: Path = Path("data/repos")
    git_timeout_seconds: int = 180
    max_file_bytes: int = 1_000_000
    chunk_size: int = 1500
    chunk_overlap: int = 150
    embed_batch_size: int = 32
    embedding_dim: int = 1536  # truncated (MRL) so pgvector can HNSW-index it (cap 2000)
    agent_recursion_limit: int = 80  # ~40 tool rounds (each round costs ~2 steps)


settings = Settings()
