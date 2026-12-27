#!/usr/bin/env python3
"""Listens to a finished recording and reports words that were repeated, skipped or changed.

The voice sometimes says part of a sentence twice; the timings that come with it do not show that.
"""
from __future__ import annotations

import difflib
import re
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

import hadith

LEAST = 5  # letters in a row; shorter differences are spelling, not speech


@lru_cache(maxsize=None)
def ears():
    from faster_whisper import WhisperModel
    return WhisperModel("small", device="cpu", compute_type="int8")


def letters(text: str) -> str:
    text = re.sub(r"\[.*?\]", " ", text).replace("ﷺ", " صلى الله عليه وسلم ")
    return re.sub("[ةه]", "ه", hadith.plain(text)).replace(" ", "")


def differences(text: str, heard: str) -> list[str]:
    a, b = letters(text), letters(heard)
    bad = []
    for kind, i, j, k, m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if (m - k) - (j - i) >= LEAST:
            bad.append(f"extra «{b[k:m]}»")
        elif (j - i) - (m - k) >= LEAST:
            bad.append(f"missing «{a[i:j]}»")
        elif kind == "replace" and j - i > LEAST + 2:
            bad.append(f"«{a[i:j]}» sounds like «{b[k:m]}»")
    return bad


def sound(mp3: Path):
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", str(mp3), "-ar", "16000", "-ac", "1", "-f", "s16le", "-"],
                         check=True, capture_output=True).stdout
    return np.frombuffer(raw, np.int16).astype(np.float32) / 32768


def hidden(wave, lines: list) -> list[str]:
    """Speech in a pause between two lines: words that are in no timing at all."""
    level = lambda part: float((part ** 2).mean() ** 0.5) if len(part) else 0.0  # noqa: E731
    frames = lambda a, b: [level(wave[n:n + 800]) for n in range(int(a * 16000), int(b * 16000) - 800, 800)]  # noqa: E731
    top, bad = max(frames(0, len(wave) / 16000)), []
    for n, (one, two) in enumerate(zip(lines, lines[1:])):
        a, b = one[-1][2], two[0][1]
        if b - a > 0.6 and sum(x > top * 0.15 for x in frames(a, b)) * 0.05 > 0.3:
            bad.append(f"extra speech after line {n + 1}")
    return bad


def listen(wave, lines: list) -> str:
    """Sentence by sentence: in one go the listener itself likes to write a sentence twice."""
    out = []
    for line in lines:
        part = wave[int(max(0, line[0][1] - 0.1) * 16000):int((line[-1][2] + 0.15) * 16000)]
        out += [s.text for s in ears().transcribe(part, language="ar", beam_size=5, condition_on_previous_text=False)[0]]
    return " ".join(out)


def faults(mp3: Path, data: dict) -> list[str]:
    sys.path.insert(0, str(hadith.ROOT / "hadith-render"))
    import render
    lines, wave = render.script_lines(data), sound(mp3)
    return hidden(wave, lines) + differences(data["text"], listen(wave, lines))
