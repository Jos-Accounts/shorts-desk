"""Small wrapper around an open model served by Ollama on the same machine (no account, no key)."""
from __future__ import annotations

import json
import os
import time
import urllib.request

MODEL = os.environ.get("MAKER_MODEL", "gemma4:26b-a4b-it-qat")
URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434") + "/api/chat"


def ask(prompt: str, schema: dict, temperature: float = 0.6, images: list[str] | None = None, tries: int = 3) -> dict:
    """One question, one JSON answer that follows `schema`."""
    msg = {"role": "user", "content": prompt}
    if images:
        msg["images"] = images
    body = {"model": MODEL, "stream": False, "format": schema, "think": False, "messages": [msg], "keep_alive": "60m",
            "options": {"num_ctx": 6144, "temperature": temperature, "num_predict": 1200}}
    last: Exception | None = None
    for n in range(tries):
        try:
            req = urllib.request.Request(URL, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
            answer = json.loads(urllib.request.urlopen(req, timeout=900).read())["message"]["content"]
            return json.loads(answer)
        except Exception as exc:  # noqa: BLE001 - busy server or cut-off JSON: ask again
            last = exc
            time.sleep(3 * (n + 1))
    raise RuntimeError(f"The text model did not answer: {last}")


def obj(**props) -> dict:
    return {"type": "object", "properties": props, "required": list(props)}


TEXT = {"type": "string"}
BOOL = {"type": "boolean"}


def one_of(*values) -> dict:
    return {"type": "string", "enum": list(values)}


def texts(n: int) -> dict:
    return {"type": "array", "items": TEXT, "minItems": n, "maxItems": n}
