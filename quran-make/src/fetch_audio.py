"""Fetch per-ayah recitation files (Hafs an Asim) from the everyayah.com CDN.

Per-ayah files keep verse boundaries exact, so on-screen text can be timed to the
real audio length of each ayah. Files are cached under cache/audio/<reciter folder>/.
"""
from __future__ import annotations

import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import CACHE, RECITERS, USER_AGENT, ayah_ref  # noqa: E402

CDN = "https://everyayah.com/data/{folder}/{ref}.mp3"


def fetch_ayah_audio(reciter_key: str, surah: int, ayah: int) -> Path:
    folder = RECITERS[reciter_key]["folder"]
    ref = ayah_ref(surah, ayah)
    dest = CACHE / "audio" / folder / f"{ref}.mp3"
    if dest.exists() and dest.stat().st_size > 1000:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    url = CDN.format(folder=folder, ref=ref)
    r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=60)
    r.raise_for_status()
    head = r.content[:3]
    is_mp3 = head.startswith(b"ID3") or (len(head) >= 2 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0)
    if not is_mp3:
        raise RuntimeError(f"Unexpected audio payload from {url}")
    dest.write_bytes(r.content)
    return dest


def audio_source_url(reciter_key: str, surah: int, ayah: int) -> str:
    return CDN.format(folder=RECITERS[reciter_key]["folder"], ref=ayah_ref(surah, ayah))


if __name__ == "__main__":
    p = fetch_ayah_audio(sys.argv[1], int(sys.argv[2]), int(sys.argv[3]))
    print(p)
