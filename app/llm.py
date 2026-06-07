from langchain.chat_models import init_chat_model
from langchain.embeddings import init_embeddings

from .config import settings


def chat_model():
    kwargs = {}
    if settings.llm_model.startswith("ollama:"):
        kwargs = {"base_url": settings.ollama_base_url, "reasoning": True}
        if settings.context_tokens:
            kwargs["num_ctx"] = settings.context_tokens  # else respect the model's Modelfile
    elif settings.openai_base_url and settings.llm_model.startswith("openai:"):
        kwargs["base_url"] = settings.openai_base_url
    return init_chat_model(settings.llm_model, **kwargs)


def embeddings():
    kwargs = {}
    if settings.embedding_model.startswith("ollama:"):
        kwargs = {"base_url": settings.ollama_base_url}
    return init_embeddings(settings.embedding_model, **kwargs)
