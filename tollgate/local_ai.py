"""Free local AI through Ollama (https://ollama.com): nothing leaves the computer, nothing to pay.

Uses Ollama's REST API on localhost with JSON-schema constrained output.
"""

from __future__ import annotations

import json
import threading
import time

import httpx2

from . import hardware
from .config import Settings
from .i18n import tr

_cache: dict[tuple[str, str], tuple[float, dict]] = {}
_cache_lock = threading.Lock()
CACHE_SECONDS = 30
NUM_CTX = 8192
MAX_REPLY_TOKENS = 3000

# Memory guard. llama.cpp inside Ollama keeps a prompt cache in RAM, up to 8 GB by default
# (--cache-ram 8192). Hybrid models such as qwen3.5 never reuse it ("forcing full prompt
# re-processing"), yet it grows by 50-300 MB with every request until the model is unloaded.
# On 11.12.2026 a long real run filled 16 GB of RAM and the swap, and the whole PC froze.
# Unloading the model frees the cache (it loads again in a few seconds), so the model is unloaded
# every UNLOAD_EVERY requests and whenever free memory is low. scripts/fix-ollama.sh also turns
# the cache off in the Ollama service (LLAMA_ARG_CACHE_RAM=0).
UNLOAD_EVERY = 8
LOW_MEMORY = 2 * 2**30           # unload the model when less RAM than this is available
MIN_MEMORY = 1 * 2**30           # below this, even after unloading, do not start a request
_requests_since_unload = 0
_guard_lock = threading.Lock()


class LocalAIError(Exception):
    pass


def _base(settings: Settings) -> str:
    return settings.ollama_url.strip().rstrip("/") or "http://localhost:11434"


def available_memory() -> int | None:
    """Bytes of RAM available without swapping (Linux and Windows); None where it cannot be read."""
    return hardware.available_memory()


def unload(settings: Settings) -> None:
    """Ask Ollama to unload the model now, which frees its prompt cache too."""
    try:
        httpx2.post(_base(settings) + "/api/generate",
                    json={"model": settings.local_model.strip(), "keep_alive": 0}, timeout=30.0)
    except httpx2.HTTPError:
        pass


def _guard_memory(settings: Settings) -> None:
    """Called before every request: keeps Ollama from eating all RAM (see UNLOAD_EVERY)."""
    global _requests_since_unload
    with _guard_lock:
        free = available_memory()
        low = free is not None and free < LOW_MEMORY
        if low or _requests_since_unload >= UNLOAD_EVERY:
            unload(settings)
            _requests_since_unload = 0
            if low:                      # Ollama's model process exits about a second after the reply
                for _ in range(10):
                    time.sleep(0.5)
                    free = available_memory()
                    if free is None or free >= LOW_MEMORY:
                        break
        if free is not None and free < MIN_MEMORY:
            raise LocalAIError("Not enough free memory for the local AI: close some programs")
        _requests_since_unload += 1


def status(settings: Settings, fresh: bool = False) -> dict:
    """{'running': bool, 'model_ready': bool, 'models': [...]} — cached for a few seconds."""
    key = (_base(settings), settings.local_model)
    now = time.monotonic()
    with _cache_lock:
        cached = _cache.get(key)
        if cached and not fresh and now - cached[0] < CACHE_SECONDS:
            return cached[1]
    result = {"running": False, "model_ready": False, "models": []}
    try:
        response = httpx2.get(_base(settings) + "/api/tags", timeout=1.5)
        if response.status_code == 200:
            models = [m.get("name", "") for m in response.json().get("models", [])]
            wanted = settings.local_model.strip()
            # "qwen3.5:2b" matches "qwen3.5:2b"; a name without a tag matches "<name>:latest"
            ready = any(m == wanted or m == f"{wanted}:latest" for m in models)
            result = {"running": True, "model_ready": ready, "models": models}
    except (httpx2.HTTPError, ValueError):
        pass
    with _cache_lock:
        _cache[key] = (now, result)
    return result


def ready(settings: Settings) -> bool:
    return settings.ai_engine == "ollama" and bool(settings.local_model.strip()) and status(settings)["model_ready"]


def pull(settings: Settings, progress) -> None:
    """Download the model through Ollama, calling progress(text) as it goes. Raises LocalAIError."""
    model = settings.local_model.strip()
    try:
        with httpx2.stream("POST", _base(settings) + "/api/pull", json={"model": model, "stream": True},
                           timeout=httpx2.Timeout(30.0, read=None)) as response:
            if response.status_code >= 400:
                raise LocalAIError(f"Ollama error {response.status_code}")
            for line in response.iter_lines():
                if not line:
                    continue
                event = json.loads(line)
                if event.get("error"):
                    raise LocalAIError(event["error"])
                total, done = event.get("total"), event.get("completed")
                if total and done:
                    progress(tr("Downloading {model}: {done} / {total} MB ({percent})", model=model,
                                done=f"{done / 2**20:.0f}", total=f"{total / 2**20:.0f}", percent=f"{done / total:.0%}"))
                else:
                    progress(f"{event.get('status', 'working')}…")
    except httpx2.HTTPError as e:
        raise LocalAIError("Ollama is not running") from e
    except ValueError as e:
        raise LocalAIError("Unexpected reply from Ollama") from e
    with _cache_lock:
        _cache.clear()
    progress(tr("✓ {model} is downloaded. Local AI is ready.", model=model))


def chat_json(settings: Settings, system: str, user: str, schema: dict, timeout: float,
              temperature: float = 0.2) -> dict:
    """One chat request whose reply must match the JSON schema."""
    payload = {
        "model": settings.local_model.strip(),
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "format": schema,
        "stream": False,
        "think": False,               # faster; reasoning models still answer in the schema
        # Ollama's default context is 4096 tokens: a 6000-character part, the "do not repeat" list
        # and the reply can exceed it, and Ollama then silently drops the start of the prompt
        # num_predict: a small model sometimes repeats itself until the context is full (a minute or more)
        "options": {"temperature": temperature, "num_ctx": NUM_CTX, "num_predict": MAX_REPLY_TOKENS},
    }
    url = _base(settings) + "/api/chat"
    _guard_memory(settings)
    try:
        response = httpx2.post(url, json=payload, timeout=timeout)
        if response.status_code == 400 and "think" in response.text:
            payload.pop("think")      # the model has no thinking switch
            response = httpx2.post(url, json=payload, timeout=timeout)
    except httpx2.TimeoutException as e:
        raise LocalAIError("The local model took too long") from e
    except httpx2.HTTPError as e:
        raise LocalAIError("Ollama is not running") from e
    if response.status_code == 404:
        raise LocalAIError(f"Model {settings.local_model} is not downloaded: run `ollama pull {settings.local_model}`")
    if response.status_code >= 400:
        raise LocalAIError(f"Ollama error {response.status_code}: {response.text[:200]}")
    try:
        content = response.json()["message"]["content"]
    except (ValueError, KeyError, TypeError) as e:
        raise LocalAIError("The local model did not return valid JSON") from e
    try:
        return json.loads(content)
    except ValueError:
        salvaged = salvage(content)
        if salvaged is None:
            raise LocalAIError("The local model did not return valid JSON") from None
        return salvaged


def salvage(content: str) -> dict | None:
    """Keep the complete items of a reply that was cut off: '{"cards": [{...}, {...}, {"que' -> 2 cards."""
    head = content.find("[")
    if head < 0:
        return None
    key = content[:head].rsplit('"', 2)
    if len(key) < 3:
        return None
    decoder, items, i = json.JSONDecoder(), [], head + 1
    while True:
        while i < len(content) and content[i] in " \t\r\n,":
            i += 1
        try:
            item, i = decoder.raw_decode(content, i)
        except ValueError:
            break
        items.append(item)
    return {key[1]: items} if items else None
