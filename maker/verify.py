#!/usr/bin/env python3
"""Two checks before the owner sees a video, and the note about them in the phone app.

  python maker/verify.py all      every waiting and coming video -> phone-data/checks.json
  python maker/verify.py FILE     faults of one video file

Text: every letter of the verse or hadith is compared with a source the maker did not use itself where there is one:
  Quran   the maker reads api.alquran.cloud, this reads Quran.com
  Hadith  the number in Bukhari or Muslim (hadith-api) and, as a second book copy, AhmedBaset/hadith-json
Video: black or frozen picture, silence, too quiet, too loud, sound and picture of different length.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHECKS = ROOT / "phone-data" / "checks.json"
RULES = 2   # raise it when the video rules change: everything is looked at again
BOOKS = {"البخاري": "bukhari", "مسلم": "muslim"}
QURAN = "https://api.quran.com/api/v4/quran/verses/uthmani?chapter_number={}"
HADITH = "https://cdn.jsdelivr.net/gh/fawazahmed0/hadith-api@1/editions/ara-{}.min.json"
SECOND = "https://cdn.jsdelivr.net/gh/AhmedBaset/hadith-json@main/db/by_book/the_9_books/{}.json"


class NoSource(Exception):
    """The source could not be read: nothing is known about the text, good or bad."""


@lru_cache(maxsize=None)
def web(url: str) -> dict:
    for n in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=60) as r:
                return json.load(r)
        except (OSError, ValueError):
            time.sleep(3 * (n + 1))
    raise NoSource(url.split("/")[2])


# ---------------------------------------------------------------- text
def quran_letters(text: str) -> str:
    """Letters and vowels as recited. The two sources write pause signs, small signs and carriers differently."""
    text = re.sub(r"[\u0640\u06d6-\u06db\u06dd-\u06e4\u06e7-\u06ed\u06dc\s\u200b-\u200f\ufeff]", "", text)
    text = text.replace("\u06e5", "").replace("\u06e6", "")
    for hamza in ("\u0654\u064e", "\u064e\u0654"):   # two ways to write the hamza before a long a
        text = text.replace(hamza, "\u0621\u064e")
    # marks on one letter in one order
    return re.sub(r"[\u064b-\u065f\u0670]+", lambda m: "".join(sorted(m[0])), text)


def letters(text: str) -> str:
    """Hadith: the bare letters, one space between words."""
    text = re.sub(r"[\u0610-\u061a\u064b-\u065f\u0670\u0640\u200b-\u200f\u202a-\u202e\ufeff]", "", text).replace("ﷺ", " صلى الله عليه وسلم ")
    text = text.replace("ى", "ي")   # the book copies write شيء and شىء, علي and على without a rule
    return " ".join(re.sub(r"[^\u0621-\u064a]+", " ", text).split())


def first_difference(ours: str, book: str) -> str:
    for a, b in zip(ours.split(), book.split()):
        if a != b:
            return f"«{a}» is «{b}» in the source"
    return "words are missing or added"


def quran_text(file: str, caption: str) -> tuple[list[str], str]:
    m = re.search(r"_(\d+)-(\d+)(?:-(\d+))?\.mp4$", file)
    said = re.search(r"﴾(.+?)﴿", caption, re.S)
    if not m or not said:
        return ["no verse found in the text"], ""
    s, a, b = int(m[1]), int(m[2]), int(m[3] or m[2])
    verses = {v["verse_key"]: v["text_uthmani"] for v in web(QURAN.format(s))["verses"]}
    if any(f"{s}:{n}" not in verses for n in range(a, b + 1)):
        return ["this verse number does not exist"], ""
    book = " ".join(verses[f"{s}:{n}"] for n in range(a, b + 1))
    same = quran_letters(said[1]) == quran_letters(book)
    return ([] if same else ["the verse differs from Quran.com"]), f"https://quran.com/{s}/{a}" + (f"-{b}" if b != a else "")


def book_texts(book: str, number: int) -> list[str]:
    return [h["text"] for h in web(HADITH.format(book))["hadiths"] if int(float(h["hadithnumber"])) == number or h.get("arabicnumber") and int(float(h["arabicnumber"])) == number]


@lru_cache(maxsize=None)
def second_book(book: str) -> str:
    return " | ".join(letters(h["arabic"]) for h in web(SECOND.format(book))["hadiths"])


def hadith_text(caption: str, spoken: list[str]) -> tuple[list[str], str]:
    """The quoted words in the caption, and the hadith lines as they stand on the screen."""
    source = re.search(r"📚(.+)", caption)
    found = [(BOOKS[b], int(n)) for b, n in re.findall(r"(البخاري|مسلم)\s*\(?([٠-٩0-9]+)", source[1] if source else "")]
    quotes = re.findall(r"«(.+?)»", caption, re.S)
    if not found or not quotes:
        return ["no hadith or no source found in the text"], ""
    link = f"https://sunnah.com/{found[0][0]}:{found[0][1]}"
    if not any(book_texts(b, n) for b, n in found):
        return ["this hadith number does not exist"], link
    first = " | ".join(letters(t) for b, n in found for t in book_texts(b, n))
    bad = []
    for text, where in [(q, "caption") for q in quotes] + [(t, "screen") for t in spoken]:
        for part in filter(None, (letters(p) for p in re.split(r"…|\.\.\.", text))):
            if part in first:
                continue
            if any(part in second_book(b) for b, _ in found):
                continue
            bad.append(f"{where}: «{part[:60]}» is not in the source word for word")
    return bad, link


def spoken_lines(name: str) -> list[str]:
    """The hadith lines of the video, from the timings the picture is drawn with."""
    meta, voice = ROOT / "hadith-render" / "meta" / f"{name}.json", ROOT / "hadith-voice" / "out" / f"{name}.json"
    if not meta.exists() or not voice.exists():
        return []
    sys.path.insert(0, str(ROOT / "hadith-render"))
    import render
    lines = render.script_lines(json.loads(voice.read_text(encoding="utf-8")))
    labels = [x.get("label", "") for x in json.loads(meta.read_text(encoding="utf-8"))["lines"]]
    return [" ".join(w for w, _, _ in line) for line, label in zip(lines, labels) if label == "الحديث"]


# ---------------------------------------------------------------- picture and sound
def faults(video: Path, tail: float = 6.0) -> list[str]:
    """tail: the quiet ending both kinds of videos have."""
    p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,duration", "-of", "json", str(video)],
                       capture_output=True, text=True)
    streams = {s["codec_type"]: float(s.get("duration") or 0) for s in json.loads(p.stdout or "{}").get("streams", [])}
    if "video" not in streams or "audio" not in streams:
        return ["the picture or the sound is missing"]
    total = streams["video"]
    bad = [] if abs(total - streams["audio"]) < 0.7 else ["sound and picture are not the same length"]
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-nostdin", "-i", str(video), "-filter_complex",
                        "[0:v]scale=270:-2,fps=10,blackdetect=d=0.7:pix_th=0.06:pic_th=0.995,freezedetect=n=0.0003:d=5[v];"
                        "[0:a]silencedetect=n=-45dB:d=3,ebur128=peak=true[a]", "-map", "[v]", "-map", "[a]", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode or re.search(r"partial file|Invalid data found|corrupt", r.stderr):
        return ["the file is damaged"]
    log = r.stderr
    dark = [float(x) for x in re.findall(r"black_start:([\d.]+)", log)]
    if dark and dark[0] < total - 4:   # the last seconds may fade out
        bad.append(f"black picture at {dark[0]:.0f}s")
    frozen = [float(x) for x in re.findall(r"freeze_start: ([\d.]+)", log)]
    if frozen and frozen[0] < total - tail:
        bad.append(f"the picture stands still at {frozen[0]:.0f}s")
    quiet = [(float(a)) for a in re.findall(r"silence_start: (-?[\d.]+)", log)]
    if any(a < total - tail for a in quiet):
        bad.append(f"silence at {max(0, min(quiet)):.0f}s")
    level = float(re.findall(r"I:\s+(-?[\d.]+|-inf) LUFS", log)[-1])
    peak = float(re.findall(r"Peak:\s+(-?[\d.]+|-inf) dBFS", log)[-1])
    if level < -24:
        bad.append(f"the sound is too quiet ({level:.0f} LUFS)")
    if level > -9 or peak > 1.5:
        bad.append(f"the sound is too loud ({level:.0f} LUFS, peak {peak:.1f})")
    return bad


# ---------------------------------------------------------------- the note for the phone app
def everything() -> int:
    sys.path.insert(0, str(ROOT / "maker"))
    import keep_ready
    today = datetime.now(timezone(timedelta(hours=3))).date().isoformat()
    old = keep_ready.read(CHECKS, {})
    new, trouble = {}, 0
    for account in ("quran", "hadith"):
        base = keep_ready.base(ROOT, account)
        coming = [e for e in keep_ready.read(base / "schedule.json", {"videos": []})["videos"] if e["date"][:10] >= today]
        for e in [*keep_ready.waiting(ROOT, account).values(), *coming]:
            f, before = e["file"], old.get(e["file"], {})
            row = {"rules": RULES, "size": e["size"]}
            try:
                name = re.sub(r"^hadith-|-[hv]\d+\.mp4$", "", f)
                row["text"], row["source"] = quran_text(f, e["caption"]) if account == "quran" else hadith_text(e["caption"], spoken_lines(name))
            except NoSource as exc:   # keep what was known
                print(f"::warning::{f}: {exc} could not be read")
                row["text"], row["source"] = before.get("text"), before.get("source", "")
            if before.get("rules") == RULES and before.get("size") == e["size"] and "video" in before:
                row["video"] = before["video"]
            elif account == "hadith":
                row["video"] = faults(next(p for d in ("drafts", "videos") if (p := base / d / f).exists()))
            else:
                url = f"https://github.com/Jos-Accounts/shorts-desk/releases/download/videos/{urllib.parse.quote(f)}"
                with tempfile.TemporaryDirectory() as tmp:
                    got = subprocess.run(["curl", "-fsSL", "--retry", "4", "-o", f"{tmp}/v.mp4", url]).returncode == 0
                    if got:
                        row["video"] = faults(Path(tmp) / "v.mp4")
            new[f] = row
            wrong = [*(row["text"] or []), *row.get("video", [])]
            trouble += bool(wrong)
            print(f"{'BAD ' if wrong else 'ok  '}{f} {'; '.join(wrong)}", flush=True)
    CHECKS.write_text(json.dumps(new, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(new)} videos, {trouble} with a problem")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    if sys.argv[1] == "all":
        sys.exit(everything())
    print(faults(Path(sys.argv[1])) or "ok")
