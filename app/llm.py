from langchain.chat_models import init_chat_model
from langchain.embeddings import init_embeddings

from .config import settings


def chat_model():
    kwargs = {}
    if settings.llm_model.startswith("ollama:"):
        kwargs = {"base_url": settings.ollama_base_url, "reasoning": True}
        if settings.context_tokens:
            kwargs["num_ctx"] = settings.context_tokens  # else respect the model's Modelfile
    elif settings.llm_model.startswith("openai:"):
        if settings.llm_base_url:
            kwargs["base_url"] = settings.llm_base_url
        if settings.llm_api_key:  # passed explicitly so a shell OPENAI_API_KEY can't win
            kwargs["api_key"] = settings.llm_api_key
    return init_chat_model(settings.llm_model, **kwargs)


def embeddings():
    kwargs = {}
    if settings.embedding_model.startswith("ollama:"):
        kwargs = {"base_url": settings.ollama_base_url}
    return init_embeddings(settings.embedding_model, **kwargs)
