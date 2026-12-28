from __future__ import annotations

import csv
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (CACHE, FONT_FILE, MAX_DURATION, MIN_DURATION, PLAN_CSV, READY, TEST, RECITERS,  # noqa: E402
                    duration_of, ffmpeg_bin, probe)
from fetch_audio import fetch_ayah_audio  # noqa: E402

SYNC_TOL = 0.3
LUFS_TARGET, LUFS_TOL = -14.0, 1.0


def loudness(video: Path) -> float | None:
    p = subprocess.run([ffmpeg_bin(), "-nostats", "-hide_banner", "-i", str(video),
                        "-af", "ebur128=peak=true", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    m = re.findall(r"I:\s+(-?\d+(?:\.\d+)?) LUFS", p.stderr)
    return float(m[-1]) if m else None


def edges(video: Path, speech_end: float) -> list[str]:
    """The recitation must start at once, carry no stray sound at either end, and not be chopped."""
    def ffmpeg(*args: str) -> str:
        return subprocess.run([ffmpeg_bin(), "-hide_banner", "-nostats", *args, "-f", "null", "-"],
                              capture_output=True, text=True, encoding="utf-8", errors="replace").stderr

    def level(start: float, seconds: float) -> float:
        log = ffmpeg("-ss", f"{start:.3f}", "-t", f"{seconds:.3f}", "-i", str(video), "-vn", "-af", "volumedetect")
        m = re.search(r"mean_volume: (-?[0-9.]+)", log)
        return float(m[1]) if m else -91.0

    out = []
    if level(0, 0.7) < -40:
        out.append("silence before the recitation starts")
    if level(speech_end - 0.08, 0.08) > -27:
        out.append("the recitation is cut off while the voice is still sounding")
    log = ffmpeg("-t", f"{speech_end:.3f}", "-i", str(video), "-vn", "-af", "silencedetect=noise=-35dB:d=0.35")
    starts = [float(x) for x in re.findall(r"silence_start: (-?[0-9.]+)", log)]
    ends = [float(x) for x in re.findall(r"silence_end: ([0-9.]+)", log)]
    quiet = list(zip(starts, ends + [speech_end] * (len(starts) - len(ends))))
    if any(a < 1.5 and b - a >= 1.5 for a, b in quiet):
        out.append("a stray sound and then silence at the start")
    # a last scrap of voice (under 0.7 s) after a pause: the first letter of the next ayah
    sound_end = quiet[-1][0] if quiet and quiet[-1][1] >= speech_end - 0.05 else speech_end
    pauses = [b for a, b in quiet if b < sound_end - 0.05]
    if pauses and sound_end - pauses[-1] < 0.7:
        out.append("a scrap of the next ayah at the end")
    return out


def check_video(d: Path) -> list[str]:
    problems: list[str] = []
    v = d / "video.mp4"
    if not v.exists():
        return [f"{d.name}: video.mp4 missing"]
    for name in ("caption.txt", "cover.jpg", "source.json"):
        if not (d / name).exists():
            problems.append(f"{name} missing")
    meta = probe(v)
    streams = {s["codec_type"]: s for s in meta["streams"]}
    vs, aus = streams.get("video", {}), streams.get("audio", {})
    if vs.get("codec_name") != "h264":
        problems.append(f"video codec {vs.get('codec_name')}")
    src0 = json.loads((d / "source.json").read_text(encoding="utf-8")) if (d / "source.json").exists() else {}
    want = tuple(src0.get("size", (1080, 1920)))
    if (vs.get("width"), vs.get("height")) != want:
        problems.append(f"size {vs.get('width')}x{vs.get('height')}")
    fps = vs.get("r_frame_rate", "0/1")
    num, den = (int(x) for x in fps.split("/"))
    if den == 0 or abs(num / den - __import__("common").FPS) > 0.01:
        problems.append(f"fps {fps}")
    if aus.get("codec_name") != "aac":
        problems.append(f"audio codec {aus.get('codec_name')}")
    dur = float(meta["format"]["duration"])
    if src0.get("audio"):
        problems += edges(v, src0["audio"][-1]["end"])
    if not (MIN_DURATION <= dur <= MAX_DURATION):
        problems.append(f"duration {dur:.2f}s outside 20-60")
    lufs = loudness(v)
    if lufs is None or abs(lufs - LUFS_TARGET) > LUFS_TOL:
        problems.append(f"loudness {lufs} LUFS (target -14 +-1)")

    src_path = d / "source.json"
    if src_path.exists():
        src = json.loads(src_path.read_text(encoding="utf-8"))
        for t in src["texts"]:
            s, a = src["surah"], t["ayah"]
            for ed, key in (("quran-uthmani", "arabic"), ("en.sahih", "english")):
                f = CACHE / "text" / f"{s:03d}{a:03d}_{ed}.json"
                if f.exists():
                    api = json.loads(f.read_text(encoding="utf-8"))["data"]
                    stored = t.get("arabic_api", t["arabic"]) if key == "arabic" else t["english"]
                    if api["text"] != stored:
                        problems.append(f"text mismatch {s}:{a} {ed}")
                else:
                    problems.append(f"no cached API response for {s}:{a} {ed}")
        caption = (d / "caption.txt").read_text(encoding="utf-8")
        for t in src["texts"]:
            if t["arabic"] not in caption:
                problems.append(f"caption missing Arabic of ayah {t['ayah']}")
        if len(caption) >= 2000:
            problems.append("caption >= 2000 chars")
        reciter = src["reciter"]["key"]
        cinematic = src.get("style") == "cinematic"
        if cinematic:
            import quran_com
            for t in src["texts"]:
                if quran_com.qpc_text(src["surah"], t["ayah"])[0] != t["qpc_hafs"]:
                    problems.append(f"qpc text mismatch {src['surah']}:{t['ayah']}")
            for p in src["phrases"]:
                if not p["word_timed"]:
                    problems.append(f"phrase at {p['start']}s has no word timing")
        t0 = 0.0
        for item in src["audio"]:
            f = (quran_com.fetch_audio(reciter, src["surah"], item["ayah"]) if cinematic
                 else fetch_ayah_audio(reciter, src["surah"], item["ayah"]))
            real = duration_of(f)
            trimmed = CACHE / "trim" / f.parent.name / f"{f.stem}.wav"   # opening silence removed
            if abs(real - item["seconds"]) > 0.05 and trimmed.exists():
                real = duration_of(trimmed)
            if abs(real - item["seconds"]) > 0.05:
                problems.append(f"ayah {item['ayah']} audio length changed")
            if abs(item["start"] - t0) > SYNC_TOL:
                problems.append(f"sync drift before ayah {item['ayah']}")
            t0 = item["end"]
        if abs(t0 - (dur - 2.5)) > SYNC_TOL and dur > MIN_DURATION:
            problems.append(f"speech end {t0:.2f}s vs video {dur:.2f}s")
        if abs(float(aus.get("duration", dur)) - dur) > 0.2:
            problems.append("audio/video duration mismatch")
    return problems


def check_plan() -> list[str]:
    rows = list(csv.DictReader(PLAN_CSV.open(encoding="utf-8")))
    problems = []
    refs = []
    for r in rows:
        for a in range(int(r["ayah_start"]), int(r["ayah_end"] or r["ayah_start"]) + 1):
            refs.append((int(r["surah"]), a, int(r["id"])))
        if r["reciter"] not in RECITERS:
            problems.append(f"plan row {r['id']}: unknown reciter")
    for i in range(len(rows)):
        window = {(s, a) for s, a, rid in refs if i < rid <= i + 30}
        seen = [(s, a) for s, a, rid in refs if i < rid <= i + 30]
        if len(seen) != len(window):
            problems.append(f"ayah repeated within 30 rows starting at plan row {i + 1}")
            break
    return problems


def check_all() -> None:
    dirs = sorted(p for p in READY.glob("*") if p.is_dir()) + sorted(p for p in TEST.glob("*") if p.is_dir())
    total_bad = 0
    for d in dirs:
        probs = check_video(d)
        total_bad += len(probs)
        print(("PASS " if not probs else "FAIL ") + d.name + ("" if not probs else " :: " + "; ".join(probs)))
    for p in check_plan():
        total_bad += 1
        print("FAIL plan :: " + p)
    print(f"{len(dirs)} videos checked, {total_bad} problems")
    if not FONT_FILE.exists():
        print("FAIL font missing")


if __name__ == "__main__":
    check_all()
