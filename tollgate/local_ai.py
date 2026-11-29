"""Free local AI through Ollama (https://ollama.com): nothing leaves the computer, nothing to pay.

Uses Ollama's REST API on localhost with JSON-schema constrained output.
"""

from __future__ import annotations

import json
import threading
import time

import httpx2

from .config import Settings
from .i18n import tr

_cache: dict[tuple[str, str], tuple[float, dict]] = {}
_cache_lock = threading.Lock()
CACHE_SECONDS = 30


class LocalAIError(Exception):
    pass


def _base(settings: Settings) -> str:
    return settings.ollama_url.strip().rstrip("/") or "http://localhost:11434"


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
    return settings.use_local_ai and bool(settings.local_model.strip()) and status(settings)["model_ready"]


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
        "options": {"temperature": temperature},
    }
    url = _base(settings) + "/api/chat"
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
        return json.loads(content)
    except (ValueError, KeyError, TypeError) as e:
        raise LocalAIError("The local model did not return valid JSON") from e
