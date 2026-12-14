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


def ask(prompt: str, model: str = MODEL, timeout: float = 120.0):
    """Returns the model's text, or None when Ollama is not running (callers then use their fallback)."""
    if not available():
        return None
    try:                                                    # RAM guard + on/off switch from settings [ai]
        from xr import config, resources
        ai = config.load().raw.get("ai", {})
        if not ai.get("enabled", True) or not resources.enough_memory(ai.get("min_free_ram_mb", 2500)):
            return None
        model = ai.get("model", model)
    except Exception:  # noqa: BLE001
        return None
    body = json.dumps({"model": model, "prompt": prompt, "stream": False, "options": {"temperature": 0}}).encode()
    req = urllib.request.Request(f"{URL}/api/generate", body, {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read()).get("response")
    except Exception:  # noqa: BLE001
        return None
