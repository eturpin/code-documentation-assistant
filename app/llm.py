from langchain.chat_models import init_chat_model
from langchain.embeddings import init_embeddings

from .config import settings


def chat_model():
    kwargs = {}
    if settings.llm_model.startswith("ollama:"):
        kwargs = {"base_url": settings.ollama_base_url, "reasoning": True}
    return init_chat_model(settings.llm_model, **kwargs)


def embeddings():
    kwargs = {}
    if settings.embedding_model.startswith("ollama:"):
        kwargs = {"base_url": settings.ollama_base_url}
    return init_embeddings(settings.embedding_model, **kwargs)
