from langchain.chat_models import init_chat_model
from langchain.embeddings import init_embeddings
from langchain_deepseek import ChatDeepSeek

from .config import settings


def chat_model():
    if settings.llm_model.startswith("ollama:"):
        kwargs = {"base_url": settings.ollama_base_url, "reasoning": True}
        if settings.context_tokens:
            kwargs["num_ctx"] = settings.context_tokens  # else respect the model's Modelfile
        return init_chat_model(settings.llm_model, **kwargs)
    if settings.llm_model.startswith("openai:"):
        # ChatDeepSeek is a ChatOpenAI subclass that maps reasoning — including
        # OpenRouter's normalized `reasoning` field — into reasoning_content, the same key
        # the app reads for "thinking" (Ollama uses it too). api_key is passed explicitly
        # so a shell OPENAI_API_KEY can't win.
        kwargs = {"model": settings.llm_model.split(":", 1)[1]}
        if settings.llm_base_url:
            kwargs["api_base"] = settings.llm_base_url
        if settings.llm_api_key:
            kwargs["api_key"] = settings.llm_api_key
        if settings.llm_base_url and "openrouter" in settings.llm_base_url:
            kwargs["extra_body"] = {"reasoning": {"enabled": True}}
        return ChatDeepSeek(**kwargs)
    return init_chat_model(settings.llm_model)


def embeddings():
    kwargs = {}
    if settings.embedding_model.startswith("ollama:"):
        kwargs = {"base_url": settings.ollama_base_url}
    return init_embeddings(settings.embedding_model, **kwargs)
