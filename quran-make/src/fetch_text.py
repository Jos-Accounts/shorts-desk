"""Fetch Quran text from api.alquran.cloud. Never type verses by hand.

Editions: quran-uthmani (Arabic, Uthmani script) and en.sahih (Saheeh International).
Each response is cached as raw JSON under cache/text/ and copied into every video's source.json.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import CACHE, USER_AGENT  # noqa: E402

API = "https://api.alquran.cloud/v1/ayah/{surah}:{ayah}/{edition}"
EDITIONS = {"arabic": "quran-uthmani", "english": "en.sahih"}


def _get(surah: int, ayah: int, edition: str) -> dict:
    cache_file = CACHE / "text" / f"{surah:03d}{ayah:03d}_{edition}.json"
    if cache_file.exists():
        return json.loads(cache_file.read_text(encoding="utf-8"))
    url = API.format(surah=surah, ayah=ayah, edition=edition)
    r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
    r.raise_for_status()
    raw = r.json()
    if raw.get("code") != 200 or "data" not in raw:
        raise RuntimeError(f"API error for {surah}:{ayah} {edition}: {raw}")
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")
    return raw


BASMALA_PREFIX = "بِسْمِ"


def strip_basmala(surah: int, ayah: int, text: str) -> tuple[str, bool]:
    """The API's ayah 1 text (except surahs 1 and 9) starts with the Basmala, which is not
    counted as verse 1 in the standard numbering. Strip the first four words for display only."""
    if surah in (1, 9) or ayah != 1 or not text.startswith(BASMALA_PREFIX):
        return text, False
    words = text.split()
    if len(words) <= 4:
        return text, False
    return " ".join(words[4:]), True


def fetch_ayah(surah: int, ayah: int) -> dict:
    """Return one ayah with both editions plus the raw responses."""
    ar_raw = _get(surah, ayah, EDITIONS["arabic"])
    en_raw = _get(surah, ayah, EDITIONS["english"])
    ar = ar_raw["data"]
    en = en_raw["data"]
    assert ar["surah"]["number"] == surah and ar["numberInSurah"] == ayah
    assert en["surah"]["number"] == surah and en["numberInSurah"] == ayah
    display_ar, basmala_removed = strip_basmala(surah, ayah, ar["text"])
    return {
        "surah": surah,
        "ayah": ayah,
        "arabic": display_ar,          # what is shown on screen and in the caption
        "arabic_api": ar["text"],      # exact API text (checked by --check)
        "basmala_removed": basmala_removed,
        "english": en["text"],
        "surah_name_ar": ar["surah"]["name"],
        "surah_name_en": ar["surah"]["englishName"],
        "surah_name_en_translit": ar["surah"]["englishNameTranslation"],
        "raw": {"arabic": ar_raw, "english": en_raw},
    }


def fetch_range(surah: int, start: int, end: int) -> list[dict]:
    return [fetch_ayah(surah, a) for a in range(start, end + 1)]


if __name__ == "__main__":
    s, a1, a2 = (int(x) for x in sys.argv[1:4]) if len(sys.argv) >= 4 else (93, 5, 5)
    for item in fetch_range(s, a1, a2):
        print(item["surah"], item["ayah"], item["surah_name_en"])
        print(item["arabic"])
        print(item["english"])
