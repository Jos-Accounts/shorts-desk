#!/usr/bin/env python3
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
import heard

VOICE_ID = (hadith.ROOT / "hadith-voice" / "voice_id.txt").read_text().strip()
URL = f"https://api.elevenlabs.io/v1/text-to-speech/{VOICE_ID}/with-timestamps?output_format=mp3_44100_128"


MODEL = "eleven_v4"


def explain(code: int, body: str) -> str:
    if "quota" in body or code == 402:
        return "ElevenLabs credits are used up. New voices will work again when the plan renews or is topped up."
    if code in (401, 403):
        return "ElevenLabs did not accept the key. Renew the ELEVEN_KEY secret on GitHub."
    return f"ElevenLabs answered with error {code}. Try again later."


def record(name: str, text: str, key: str) -> tuple[bytes, dict]:
    body = {"text": text, "model_id": MODEL, "language_code": "ar",
            "voice_settings": {"stability": 0.35, "similarity_boost": 0.75}}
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
    print(f"voice: {name} · {seconds:.0f} s", flush=True)
    data = {"text": text, "voice_id": VOICE_ID, "model": MODEL, "alignment": al}
    return base64.b64decode(answer["audio_base64"]), data


def speak(name: str, key: str) -> bool:
    """Up to three takes; one with repeated, missing or extra words is never kept."""
    text = (hadith.SCRIPTS / f"{name}.txt").read_text(encoding="utf-8").strip()
    hadith.VOICES.mkdir(parents=True, exist_ok=True)
    mp3 = hadith.VOICES / f"{name}.mp3"
    for take in range(3):
        if take:  # fewer directions, fewer stumbles
            text = text.replace(hadith.GENTLE + " ", "")
        audio, data = record(name, text, key)
        mp3.write_bytes(audio)
        bad = heard.faults(mp3, data)
        if not bad:
            mp3.with_suffix(".json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            return True
        print(f"  take {take + 1} of {name}: {'; '.join(bad)}", flush=True)
        mp3.unlink()
    return False


if __name__ == "__main__":
    todo = hadith.without_voice()[:int(sys.argv[1])]
    if todo:
        secret = os.environ.get("ELEVENLABS_API_KEY") or sys.exit("::error::The ELEVEN_KEY secret is missing on GitHub.")
        good = [item for item in todo if speak(item, secret)]
        for item in set(todo) - set(good):
            held = json.loads(hadith.HELD.read_text(encoding="utf-8")) if hadith.HELD.exists() else []
            hadith.HELD.write_text(json.dumps(sorted({*held, item}), ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
            print(f"::warning::{item} was set aside: the voice did not read it cleanly in three takes")
        todo = good
    print(f"voices ready: {len(todo)}")
