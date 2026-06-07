import json
import urllib.request
from functools import lru_cache

from .config import settings

DEFAULT_WINDOW = 8192
OLLAMA_DEFAULT_NUM_CTX = 4096  # what Ollama uses when a model sets no num_ctx


def estimate_tokens(text: str) -> int:
    return len(text) // 4  # rough but provider-agnostic; only used to trigger compaction


def _get_json(url: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=5) as resp:
        return json.loads(resp.read())


def _ollama_window(name: str) -> int:
    show = _get_json(f"{settings.ollama_base_url}/api/show", {"model": name})
    for line in show.get("parameters", "").splitlines():
        parts = line.split()
        if parts and parts[0] == "num_ctx":
            return int(parts[1])
    return OLLAMA_DEFAULT_NUM_CTX


def _openrouter_window(name: str) -> int:
    for model in _get_json("https://openrouter.ai/api/v1/models")["data"]:
        if model.get("id") == name:
            return int(model["context_length"])
    raise KeyError(name)


@lru_cache(maxsize=8)
def context_window(model: str) -> int:
    """Best-effort context window for the active model. Ollama and OpenRouter expose it
    via their APIs; anything else falls back to the override or a safe default."""
    if settings.context_tokens:
        return settings.context_tokens
    provider, _, name = model.partition(":")
    try:
        if provider == "ollama":
            return _ollama_window(name)
        if "openrouter" in (settings.openai_base_url or ""):
            return _openrouter_window(name)
    except Exception:
        pass  # network/parse failure → default
    return DEFAULT_WINDOW
