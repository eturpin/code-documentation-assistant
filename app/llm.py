from langchain.chat_models import init_chat_model
from langchain.embeddings import init_embeddings
from langchain_core.embeddings import Embeddings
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


class _Truncated(Embeddings):
    """Matryoshka-truncate embeddings to settings.embedding_dim so pgvector can HNSW-index
    them (cap 2000). Valid for MRL models (qwen3-embedding, OpenAI/Gemini); cosine is
    scale-invariant so no renormalization needed. Cloud models also get the dim natively."""

    def __init__(self, base):
        self._base = base
        self._dim = settings.embedding_dim

    def embed_documents(self, texts):
        return [v[: self._dim] for v in self._base.embed_documents(texts)]

    def embed_query(self, text):
        return self._base.embed_query(text)[: self._dim]


def embeddings():
    model = settings.embedding_model
    kwargs = {}
    if model.startswith("ollama:"):
        kwargs["base_url"] = settings.ollama_base_url
    elif model.startswith("openai:"):
        base_url = settings.embedding_base_url or settings.llm_base_url
        api_key = settings.embedding_api_key or settings.llm_api_key
        if base_url:
            kwargs["base_url"] = base_url
        if api_key:
            kwargs["api_key"] = api_key
    # _Truncated handles the MRL reduction, so any ≥embedding_dim model works as-is.
    return _Truncated(init_embeddings(model, **kwargs))
