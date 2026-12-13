from __future__ import annotations
import json
from pathlib import Path

FILE = Path(__file__).resolve().parent.parent / "model-settings.json"

def generation_options(model, default_system, path=None):
    default = (default_system, {"num_ctx": 4096, "num_predict": 600}, False)
    if model.lower() != "qwen3.5:4b":
        return default
    try:
        with (path or FILE).open("r", encoding="utf-8-sig") as stream:
            data = json.loads(stream.read(16385))
        if not isinstance(data, dict):
            return default
    except (OSError, ValueError, RecursionError):
        return default
    def bounded(key, low, high, kind, fallback):
        value = data.get(key)
        return value if type(value) in kind and low <= value <= high else fallback
    options = {
        "num_ctx": bounded("num_ctx", 2048, 8192, (int,), 4096),
        "num_predict": bounded("num_predict", 64, 2048, (int,), 600),
    }
    if data.get("custom_temperature") is True:
        x = bounded("temperature", 0, 2, (float, int), None)
        if x is not None: options["temperature"] = x
    prompt = data.get("system")
    system = prompt.strip() if isinstance(prompt, str) and 0 < len(prompt.strip()) <= 1500 else default_system
    return system, options, data.get("think") is True
