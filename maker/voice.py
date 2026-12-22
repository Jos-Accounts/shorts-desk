#!/usr/bin/env python3
"""New hadith videos, step 2: read the scripts aloud with ElevenLabs (same voice and settings as the current videos).

  python maker/voice.py 5     voices for up to 5 scripts that have none yet

Needs ELEVENLABS_API_KEY. A script that already has a voice is never paid for twice.
"""
from __future__ import annotations

import base64
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

import hadith

VOICE_ID = (hadith.ROOT / "hadith-voice" / "voice_id.txt").read_text().strip()
URL = f"https://api.elevenlabs.io/v1/text-to-speech/{VOICE_ID}/with-timestamps?output_format=mp3_44100_128"


def explain(code: int, body: str) -> str:
    if "quota" in body or code == 402:
        return "ElevenLabs credits are used up. New voices will work again when the plan renews or is topped up."
    if code in (401, 403):
        return "ElevenLabs did not accept the key. Renew the ELEVENLABS_API_KEY secret on GitHub."
    return f"ElevenLabs answered with error {code}. Try again later."


def speak(name: str, key: str) -> None:
    text = (hadith.SCRIPTS / f"{name}.txt").read_text(encoding="utf-8").strip()
    body = {"text": text, "model_id": "eleven_v3", "language_code": "ar",
            "voice_settings": {"stability": 0.5, "similarity_boost": 0.8, "style": 0.0, "use_speaker_boost": True}}
    for n in range(3):
        req = urllib.request.Request(URL, data=json.dumps(body).encode(), headers={"xi-api-key": key, "Content-Type": "application/json"})
        try:
            answer = json.loads(urllib.request.urlopen(req, timeout=300).read())
            break
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode(errors="replace")
            print(f"{name}: {exc.code} {detail[:200]}", flush=True)
            if exc.code not in (429, 500, 502, 503, 504) or n == 2 or "quota" in detail:
                raise SystemExit(f"::error::{explain(exc.code, detail)}") from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            if n == 2:
                raise SystemExit("::error::ElevenLabs could not be reached. Try again later.") from exc
        time.sleep(10 * (n + 1))
    al = answer["alignment"]
    spoken = len(re.sub(r"\[.*?\]", "", text).split())
    seconds = al["character_end_times_seconds"][-1]
    if "".join(al["characters"]).count("\n") != text.count("\n") or not spoken * 0.25 < seconds < spoken * 2.2:
        raise SystemExit(f"::error::The voice for {name} came back incomplete. Press the button again.")
    hadith.VOICES.mkdir(parents=True, exist_ok=True)
    data = {"text": text, "voice_id": VOICE_ID, "model": "eleven_v3", "alignment": al}
    (hadith.VOICES / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    (hadith.VOICES / f"{name}.mp3").write_bytes(base64.b64decode(answer["audio_base64"]))
    print(f"voice: {name} · {seconds:.0f} s", flush=True)


if __name__ == "__main__":
    todo = hadith.without_voice()[:int(sys.argv[1])]
    if todo:
        secret = os.environ.get("ELEVENLABS_API_KEY") or sys.exit("::error::The ELEVENLABS_API_KEY secret is missing on GitHub.")
        for item in todo:
            speak(item, secret)
    print(f"voices ready: {len(todo)}")
