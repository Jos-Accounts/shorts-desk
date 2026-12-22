"""Quran.com API v4: KFGQPC Hafs text (for the Uthmanic Hafs font) and per-ayah audio with word timings.

Every raw response is cached in cache/text/ and copied into each video's source.json.
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import CACHE, LOCAL_RECITERS, QURAN_COM_RECITATION, USER_AGENT, ayah_ref  # noqa: E402

API = "https://api.quran.com/api/v4"
AUDIO_CDN = "https://verses.quran.com/"
WAQF = re.compile(r"[ۖ-ۜ]")       # small high pause marks (sala, qala, jim, meem, la, three dots)
AYAH_NUM = re.compile(r"[  ]*[٠-٩]+$")
MARKS = re.compile(r"[ؐ-ًؚ-ٰٟۖ-ࣰۭ-ࣿ]")


def _get_json(url: str, cache_file: Path) -> dict:
    if cache_file.exists():
        return json.loads(cache_file.read_text(encoding="utf-8"))
    for i in range(4):
        r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
        if r.status_code == 200:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            cache_file.write_text(r.text, encoding="utf-8")
            return r.json()
        time.sleep(2 * (i + 1))
    r.raise_for_status()


def qpc_text(surah: int, ayah: int) -> tuple[str, dict]:
    """KFGQPC Hafs text of one ayah, ending with its number (rendered as an ayah-end ornament by the font)."""
    raw = _get_json(f"{API}/quran/verses/qpc_hafs?verse_key={surah}:{ayah}",
                    CACHE / "text" / f"{ayah_ref(surah, ayah)}_qpc_hafs.json")
    return raw["verses"][0]["text_qpc_hafs"], raw


def recitation(reciter_key: str, surah: int, ayah: int) -> tuple[str, list[tuple[int, int, int]], dict]:
    """(audio url, [(word_position, start_ms, end_ms)], raw response) for one ayah."""
    if reciter_key in LOCAL_RECITERS:
        import local_reciter
        return local_reciter.recitation(reciter_key, surah, ayah)
    rid = QURAN_COM_RECITATION[reciter_key]
    raw = _get_json(f"{API}/verses/by_key/{surah}:{ayah}?audio={rid}",
                    CACHE / "text" / f"{ayah_ref(surah, ayah)}_audio{rid}.json")
    a = raw["verse"]["audio"]
    url = a["url"]
    url = "https:" + url if url.startswith("//") else (url if url.startswith("http") else AUDIO_CDN + url)
    segs = []
    for s in a.get("segments") or []:
        if len(s) >= 4:
            segs.append((int(s[1]), int(s[2]), int(s[3])))
        elif len(s) == 3:
            segs.append((int(s[0]) + 1, int(s[1]), int(s[2])))
    return url, segs, raw


def fetch_audio(reciter_key: str, surah: int, ayah: int) -> Path:
    if reciter_key in LOCAL_RECITERS:
        import local_reciter
        return local_reciter.fetch_audio(reciter_key, surah, ayah)
    url, _, _ = recitation(reciter_key, surah, ayah)
    out = CACHE / "audio" / f"qc{QURAN_COM_RECITATION[reciter_key]}" / f"{ayah_ref(surah, ayah)}.mp3"
    if out.exists() and out.stat().st_size > 1000:
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    for i in range(4):
        r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=60)
        if r.status_code == 200 and len(r.content) > 1000:
            b = r.content
            if not (b[:3] == b"ID3" or (b[0] == 0xFF and (b[1] & 0xE0) == 0xE0)):
                raise RuntimeError(f"not an mp3: {url}")
            out.write_bytes(b)
            return out
        time.sleep(2 * (i + 1))
    raise RuntimeError(f"audio download failed: {url} ({r.status_code})")


def words_of(text: str) -> list[str]:
    """Split qpc text into words. The trailing ayah number stays attached to the last word (NBSP)."""
    return [w for w in text.split(" ") if w]


def phrases(words: list[str], max_chars: int, gaps: list[float] | None = None) -> list[tuple[int, int]]:
    """Split one ayah's words into display phrases: break after pause marks, then split any phrase longer
    than max_chars base letters at the reciter's longest breath (gaps[i] = silence after word i, seconds),
    keeping the pieces reasonably balanced. Returns (first_word_idx, last_word_idx_exclusive)."""
    def letters(w: str) -> int:  # base letters only: harakat and small marks take no width
        return len(MARKS.sub("", AYAH_NUM.sub("", w)))

    def split(a: int, b: int) -> list[tuple[int, int]]:
        length = sum(letters(w) for w in words[a:b]) + (b - a - 1)
        if length <= max_chars or b - a < 2:
            return [(a, b)]
        best, best_score = None, None
        acc = 0
        for i in range(a, b - 1):
            acc += letters(words[i]) + 1
            left, right = acc - 1, length - acc
            if min(left, right) < max_chars * 0.3:
                continue
            gap = gaps[i] if gaps and i < len(gaps) else 0.0
            score = abs(left - right) / max(length, 1) - 2.0 * min(gap, 0.6)
            if best_score is None or score < best_score:
                best, best_score = i + 1, score
        if best is None:
            return [(a, b)]
        return split(a, best) + split(best, b)

    cuts, start = [], 0
    for i, w in enumerate(words):
        if WAQF.search(AYAH_NUM.sub("", w)) or i == len(words) - 1:
            cuts.append((start, i + 1))
            start = i + 1
    out = []
    for a, b in cuts:
        out += split(a, b)
    return out

