"""Optional local LLM through Ollama's HTTP API (http://127.0.0.1:11434). Never required: every caller has a
rule-based fallback. Recommended for this PC (8 GB RAM, ~1 GB free while trading tools run): a 1.5 B model,
e.g. `ollama pull qwen2.5:1.5b` (~1 GB RAM) - and only when the trading runners are idle."""

import json
import urllib.request

URL = "http://127.0.0.1:11434"
MODEL = "qwen2.5:1.5b"


def available(timeout: float = 1.0) -> bool:
    try:
        with urllib.request.urlopen(f"{URL}/api/tags", timeout=timeout) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001
        return False


LAST_ERROR = None   # why the last ask() returned None (for reports; never raised)


def loaded(model: str = MODEL, timeout: float = 2.0) -> bool:
    """True if Ollama already holds the model in memory (then asking needs no new RAM)."""
    try:
        with urllib.request.urlopen(f"{URL}/api/ps", timeout=timeout) as r:
            return any(m.get("name") == model for m in json.loads(r.read()).get("models", []))
    except Exception:  # noqa: BLE001
        return False


def ask(prompt: str, model: str = MODEL, timeout: float = 120.0, num_ctx: int | None = None):
    """Returns the model's text, or None when Ollama is not running (callers then use their fallback)."""
    global LAST_ERROR
    LAST_ERROR = None
    if not available():
        LAST_ERROR = "ollama_not_running"
        return None
    try:                                                    # RAM guard + on/off switch from settings [ai]
        from xr import config, resources
        ai = config.load().raw.get("ai", {})
        model = ai.get("model", model)
        if not ai.get("enabled", True):
            LAST_ERROR = "ai_disabled"
            return None
        if not loaded(model) and not resources.enough_memory(ai.get("min_free_ram_mb", 2500)):
            LAST_ERROR = "not_enough_free_ram_to_load_model"
            return None
    except Exception as e:  # noqa: BLE001
        LAST_ERROR = f"settings: {type(e).__name__}"
        return None
    body = json.dumps({"model": model, "prompt": prompt, "stream": False, "options": {"temperature": 0, **({"num_ctx": num_ctx} if num_ctx else {})}}).encode()
    req = urllib.request.Request(f"{URL}/api/generate", body, {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read()).get("response")
    except Exception as e:  # noqa: BLE001
        LAST_ERROR = f"request: {type(e).__name__}: {e}"[:200]
        return None
