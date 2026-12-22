"""Build Quran-recitation shorts.

  python src/make_video.py --next           next unused plan row -> output/ready/<date>_<surah>-<ayah>/
  python src/make_video.py --batch 5        next 5 unused rows, one a day on the free days from tomorrow
  python src/make_video.py --entry 3        build plan row id 3 into output/test/ (QA videos)
  python src/make_video.py --check          re-verify everything in output/ready (and output/test)
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402
from common import (CACHE, CONTENT, FPS, H, MAX_DURATION, MIN_DURATION, PLAN_CSV, READY, POSTED,
                    RECITERS, TEST, W, duration_of, ffmpeg_bin, probe, run)  # noqa: E402
from fetch_audio import audio_source_url, fetch_ayah_audio  # noqa: E402
from fetch_text import fetch_ayah  # noqa: E402
import render  # noqa: E402

FOOTAGE_CSV = CONTENT / "footage_candidates.csv"
FOOTAGE_DIR = common.ASSETS / "footage"
REVIEW_DIR = CACHE / "review"
WORK = CACHE / "work"

# plan theme -> footage themes (only clips marked approved=yes are used)
THEME_FOOTAGE = {
    "hope": ["night", "clouds"],
    "forgiveness": ["rain", "night"],
    "patience": ["clouds", "desert"],
    "mercy": ["sea", "clouds"],
    "hereafter": ["night", "lantern"],
    "gratitude": ["desert", "lantern"],
    "trust": ["candle", "mosque"],
    "jumuah": ["mosque", "lantern"],
}
EXTRA_THEME_FOOTAGE = {"mosque": ["mosque"], "lantern": ["lantern"], "candle": ["candle"]}


# ---------- plan and scheduling ----------

def read_plan() -> list[dict]:
    with PLAN_CSV.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def used_ids() -> set[str]:
    used = set()
    for d in list(READY.glob("*")) + list(POSTED.glob("*")) + list(TEST.glob("*")):
        meta = d / "source.json"
        if meta.exists():
            used.add(json.loads(meta.read_text(encoding="utf-8"))["plan_id"])
    return used


def last_scheduled_date() -> dt.date | None:
    dates = []
    for d in list(READY.glob("*")) + list(POSTED.glob("*")):
        try:
            dates.append(dt.date.fromisoformat(d.name[:10]))
        except ValueError:
            pass
    return max(dates) if dates else None


def next_slots(n: int) -> list[dt.date]:
    """The next n free days (one video a day), starting tomorrow and skipping days already scheduled."""
    taken = set()
    for d in list(READY.glob("*")) + list(POSTED.glob("*")):
        try:
            taken.add(dt.date.fromisoformat(d.name[:10]))
        except ValueError:
            pass
    day, out = dt.date.today() + dt.timedelta(days=1), []
    while len(out) < n:
        if day not in taken:
            out.append(day)
        day += dt.timedelta(days=1)
    return out


def pick_entry(rows: list[dict], used: set[str], day: dt.date | None) -> dict:
    want_jumuah = day is not None and day.weekday() == 4  # Friday
    for r in rows:
        if r["id"] in used:
            continue
        if (r["kind"] == "jumuah") == want_jumuah:
            return r
    for r in rows:  # fall back to any unused row
        if r["id"] not in used:
            return r
    raise SystemExit("plan exhausted")


# ---------- footage ----------

def approved_clips(theme: str) -> list[Path]:
    themes = THEME_FOOTAGE.get(theme, ["night"])
    clips = []
    if not FOOTAGE_CSV.exists():
        return clips
    with FOOTAGE_CSV.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row.get("approved", "").lower() != "yes":
                continue
            if row["theme"] not in themes:
                continue
            p = FOOTAGE_DIR / f"{row['id']}.{'webm' if row['download_url'].endswith('webm') else 'mp4'}"
            if p.exists():
                clips.append(p)
    return clips


GEN_TINTS = {  # gradient colours (dark) used when no approved stock clip exists
    "hope": ("0x0a1830", "0x34507a"), "forgiveness": ("0x0c1219", "0x2c3a4c"),
    "patience": ("0x12100c", "0x47382a"), "mercy": ("0x0a1e26", "0x2c4d5a"),
    "hereafter": ("0x07080d", "0x262d44"), "gratitude": ("0x17130a", "0x4d4028"),
    "trust": ("0x0c0f16", "0x333d4f"), "jumuah": ("0x0e1014", "0x3a414d"),
}


def generated_bg(theme: str, seconds: float = 40.0) -> Path:
    """Dark animated gradient with film grain, used when no approved stock clip exists.
    Not stock footage: see docs/DECISIONS.md."""
    c0, c1 = GEN_TINTS.get(theme, GEN_TINTS["hope"])
    out = WORK / f"gen_{theme}.mp4"
    if not out.exists():
        WORK.mkdir(parents=True, exist_ok=True)
        run([ffmpeg_bin(), "-y", "-v", "error", "-f", "lavfi",
             "-i", f"gradients=s={W}x{H}:c0={c0}:c1={c1}:speed=0.004:n=2:d={seconds}:r={FPS}",
             "-vf", "noise=alls=10:allf=t+u,gblur=sigma=6,eq=brightness=-0.05:contrast=1.05",
             "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", str(out)])
    return out


def pick_clip(entry_id: str, theme: str) -> Path:
    clips = approved_clips(theme)
    if not clips:
        return generated_bg(theme)
    h = int(hashlib.sha256(entry_id.encode()).hexdigest(), 16)
    return clips[h % len(clips)]


def concat_line(p: Path) -> str:
    """One line of an ffmpeg concat list. Bare file name only: apostrophes in the folder path break ffmpeg
    concat lists, so callers run ffmpeg with cwd set to the list's folder."""
    return "file '" + p.name + "'\n"


def make_loop(clip: Path, seconds: float, out: Path) -> Path:
    """Crop to 9:16, darken 40 %, fade to black at both ends of each pass, and repeat to cover `seconds`."""
    seg = out.with_name(out.stem + "_seg.mp4")
    src_len = min(duration_of(clip), 60.0)
    run([ffmpeg_bin(), "-y", "-v", "error", "-i", str(clip), "-an", "-t", f"{src_len:.3f}",
         "-vf", (f"fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
                 "colorchannelmixer=0.6:0:0:0:0:0.6:0:0:0:0:0.6:0,"
                 f"fade=t=in:st=0:d=0.6,fade=t=out:st={src_len - 0.6:.3f}:d=0.6"),
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", str(seg)])
    d = duration_of(seg)
    n = max(1, int(seconds / max(d - 1.2, 0.5)) + 2)
    lst = out.with_suffix(".txt")
    lst.write_text("".join(concat_line(seg) for _ in range(n)), encoding="utf-8")
    run([ffmpeg_bin(), "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst.name,
         "-t", f"{seconds:.3f}", "-c", "copy", out.name], cwd=str(out.parent))
    return out


# ---------- audio ----------

def build_audio(files: list[Path], total: float, out: Path) -> Path:
    """Concatenate per-ayah files, loudness-normalise to about -14 LUFS, pad with silence to `total`."""
    lst = out.with_suffix(".txt")
    for f in files:  # concat list uses bare names, so copy the ayah files next to it
        shutil.copyfile(f, out.parent / f.name)
    lst.write_text("".join(concat_line(f) for f in files), encoding="utf-8")
    raw = out.with_name(out.stem + "_raw.wav")
    run([ffmpeg_bin(), "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst.name,
         "-af", "aresample=48000,apad", "-t", f"{total:.3f}", "-c:a", "pcm_s16le", raw.name],
        cwd=str(out.parent))
    # two-pass loudnorm: measure first, then apply the measured values linearly (accurate on short clips)
    p = subprocess.run([ffmpeg_bin(), "-hide_banner", "-nostats", "-i", raw.name, "-af",
                        "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(out.parent))
    j = json.loads(p.stderr[p.stderr.rindex("{"): p.stderr.rindex("}") + 1])
    af = (f"loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={j['input_i']}:measured_TP={j['input_tp']}:"
          f"measured_LRA={j['input_lra']}:measured_thresh={j['input_thresh']}:offset={j['target_offset']}:linear=true")
    run([ffmpeg_bin(), "-y", "-v", "error", "-i", raw.name, "-af", af, "-t", f"{total:.3f}",
         "-c:a", "pcm_s16le", out.name], cwd=str(out.parent))
    return out


# ---------- composition ----------

def compose(cards: list[Path], starts_ends: list[tuple[float, float]], credit: Path, total: float,
            bg: Path, audio: Path, out: Path) -> None:
    cmd = [ffmpeg_bin(), "-y", "-v", "error", "-i", str(bg), "-i", str(audio)]
    for c in cards:
        cmd += ["-loop", "1", "-framerate", str(FPS), "-i", str(c)]
    cmd += ["-loop", "1", "-framerate", str(FPS), "-i", str(credit)]
    parts = []
    # Ken Burns slow zoom (1.0 -> ~1.10) on the dark, vignetted background
    parts.append(
        f"[0:v]trim=duration={total:.3f},setpts=PTS-STARTPTS,"
        f"zoompan=z='min(1+0.00011*on,1.1)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps={FPS},"
        f"vignette=PI/4[bg0]")
    label = "bg0"
    for i, (s, e) in enumerate(starts_ends):
        k = i + 2
        parts.append(
            f"[{k}:v]format=rgba,fade=t=in:st={s:.3f}:d=0.35:alpha=1,"
            f"fade=t=out:st={max(s, e - 0.35):.3f}:d=0.35:alpha=1[c{i}]")
        parts.append(f"[{label}][c{i}]overlay=0:0:enable='between(t,{s:.3f},{e:.3f})'[v{i}]")
        label = f"v{i}"
    ck = len(cards) + 2
    cs = total - 2.0
    parts.append(f"[{ck}:v]format=rgba,fade=t=in:st={cs:.3f}:d=0.4:alpha=1[cr]")
    parts.append(f"[{label}][cr]overlay=0:0:enable='gte(t,{cs:.3f})'[vout]")
    fc = ";".join(parts)
    cmd += ["-filter_complex", fc, "-map", "[vout]", "-map", "1:a",
            "-t", f"{total:.3f}", "-r", str(FPS),
            "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
            "-profile:v", "high", "-movflags", "+faststart",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", str(out)]
    run(cmd)


# ---------- caption ----------

def build_caption(entry: dict, ayat: list[dict], reciter: dict) -> str:
    ar = " ".join(a["arabic"] for a in ayat)
    en = " ".join(a["english"] for a in ayat)
    s = ayat[0]
    ref = f"{s['ayah']}" if len(ayat) == 1 else f"{s['ayah']}-{ayat[-1]['ayah']}"
    tags = f"#quran #قران_كريم #islamic_video #تلاوة_خاشعة {reciter['hashtag']}"
    surah_ar = re.sub(r"^سُورَةُ\s*", "", s["surah_name_ar"])  # API name already starts with "سورة"
    txt = (f"﴾{ar}﴿\n- - -\n"
           f"سورة {surah_ar} : القارئ {reciter['name_ar']}\n"
           f"{s['surah_name_en']} {s['surah']}:{ref} · {reciter['name']}\n"
           f"{en}\n{tags}")
    return txt[:1990]


STYLE = {"style": "cinematic", "aspect": "16x9"}  # set from the command line


def make(entry: dict, out_dir: Path, date_label: str) -> Path:
    if STYLE["style"] == "cinematic":
        import cinematic
        return cinematic.make(entry, out_dir, date_label, STYLE["aspect"])
    return make_classic(entry, out_dir, date_label)


def make_classic(entry: dict, out_dir: Path, date_label: str) -> Path:
    surah = int(entry["surah"])
    a1 = int(entry["ayah_start"])
    a2 = int(entry["ayah_end"] or a1)
    reciter_key = entry["reciter"]
    reciter = dict(RECITERS[reciter_key])
    reciter.setdefault("name_ar", reciter["name"])

    ayat = [fetch_ayah(surah, a) for a in range(a1, a2 + 1)]
    for a in ayat:
        a["surah_name_ar"] = a["surah_name_ar"]
    audio_files = [fetch_ayah_audio(reciter_key, surah, a["ayah"]) for a in ayat]
    durs = [duration_of(f) for f in audio_files]
    speech = sum(durs)
    total = max(MIN_DURATION, speech + 2.5)
    if total > MAX_DURATION:
        raise SystemExit(f"entry {entry['id']} too long: {total:.1f}s")

    # text timing follows each ayah's real audio length (exact boundaries)
    starts, t = [], 0.0
    for d in durs:
        starts.append((t, t + d))
        t += d

    WORK.mkdir(parents=True, exist_ok=True)
    tag = f"{entry['id']}_{surah}-{a1}-{a2}"
    work = WORK / tag
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)

    cards = render.render_cards(ayat, work)
    credit = render.render_credit(
        ayat[0]["surah_name_ar"],
        f"{ayat[0]['surah_name_en']} {surah}:{a1 if a1 == a2 else f'{a1}-{a2}'} · {reciter['name']}",
        work / "credit.png")
    clip = pick_clip(entry["id"], entry["theme"])
    bg = make_loop(clip, total, work / "bg.mp4")
    audio = build_audio(audio_files, total, work / "audio.wav")

    out_dir.mkdir(parents=True, exist_ok=True)
    video = out_dir / "video.mp4"
    compose(cards, starts, credit, total, bg, audio, video)

    # cover (frame at 1.5 s) and QA frames
    run([ffmpeg_bin(), "-y", "-v", "error", "-ss", "1.5", "-i", str(video), "-frames:v", "1",
         "-q:v", "3", str(out_dir / "cover.jpg")])
    qa = out_dir / "qa_frames"
    qa.mkdir(exist_ok=True)
    for name, ts in [("f1", 1.0), ("f2", starts[0][1] - 0.3 if len(starts) == 1 else starts[len(starts)//2][0] + 0.8),
                     ("f3", total - 1.0), ("f4", total - 0.2)]:
        run([ffmpeg_bin(), "-y", "-v", "error", "-ss", f"{ts:.2f}", "-i", str(video), "-frames:v", "1",
             str(qa / f"{name}.png")])
    common.make_qa_sheet(qa)

    caption = build_caption(entry, ayat, reciter)
    (out_dir / "caption.txt").write_text(caption, encoding="utf-8")

    source = {
        "plan_id": entry["id"],
        "date_label": date_label,
        "surah": surah,
        "ayah_start": a1,
        "ayah_end": a2,
        "theme": entry["theme"],
        "kind": entry["kind"],
        "reciter": {"key": reciter_key, "name": reciter["name"], "folder": reciter["folder"]},
        "audio": [{"ayah": a["ayah"], "url": audio_source_url(reciter_key, surah, a["ayah"]),
                   "file": f.name, "seconds": round(d, 3), "start": round(s, 3), "end": round(e, 3)}
                  for a, f, d, (s, e) in zip(ayat, audio_files, durs, starts)],
        "footage": {"file": clip.name, "theme": entry["theme"]},
        "duration": round(total, 3),
        "texts": [{"ayah": a["ayah"], "arabic": a["arabic"], "arabic_api": a["arabic_api"],
                   "basmala_removed": a["basmala_removed"], "english": a["english"],
                   "api_raw": a["raw"]} for a in ayat],
        "sources": {"text": "https://api.alquran.cloud/v1/ayah/{surah}:{ayah}/quran-uthmani and /en.sahih",
                    "license_note": "See docs/SOURCES.md"},
    }
    (out_dir / "source.json").write_text(json.dumps(source, ensure_ascii=False, indent=2), encoding="utf-8")
    print("built", out_dir, f"{total:.2f}s")
    return out_dir


def out_dir_for(entry: dict, day: dt.date) -> Path:
    a1, a2 = entry["ayah_start"], entry["ayah_end"]
    ref = f"{entry['surah']}-{a1}" + (f"-{a2}" if a2 and a2 != a1 else "")
    return READY / f"{day.isoformat()}_{ref}"


def cmd_next() -> None:
    rows = read_plan()
    day = next_slots(1)[0]
    entry = pick_entry(rows, used_ids(), day)
    make(entry, out_dir_for(entry, day), day.isoformat())


def cmd_batch(n: int) -> None:
    rows = read_plan()
    skipped: set[str] = set()      # rows that failed to build (too long, recording problem): try the next row
    for day in next_slots(n):
        while True:
            entry = pick_entry(rows, used_ids() | skipped, day)
            try:
                make(entry, out_dir_for(entry, day), day.isoformat())
                break
            except SystemExit as e:
                print(f"skipped plan row {entry['id']}: {e}")
                skipped.add(entry["id"])
                shutil.rmtree(out_dir_for(entry, day), ignore_errors=True)


def cmd_entry(entry_id: str, date: str | None = None) -> None:
    rows = read_plan()
    entry = next(r for r in rows if r["id"] == entry_id)
    if date:  # rebuild a scheduled video in place (same folder name as the batch)
        day = dt.date.fromisoformat(date)
        make(entry, out_dir_for(entry, day), day.isoformat())
    else:
        tag = f"test_{entry['id']}_{entry['surah']}-{entry['ayah_start']}"
        if STYLE["aspect"] != "16x9" or os.environ.get("QS_BACKGROUND"):   # keep other samples side by side
            tag += f"_{STYLE['aspect']}_{os.environ.get('QS_BACKGROUND', 'owner')}"
        make(entry, TEST / tag, "test")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--next", action="store_true")
    ap.add_argument("--batch", type=int)
    ap.add_argument("--entry")
    ap.add_argument("--date", help="with --entry: rebuild into output/ready/<date>_... instead of output/test")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--style", choices=["cinematic", "classic"], default="cinematic")
    ap.add_argument("--aspect", choices=["9x16", "16x9"], default="16x9")  # owner approved the landscape owner style on 2026-11-28
    args = ap.parse_args()
    STYLE.update(style=args.style, aspect=args.aspect)
    common.load_env()
    if args.next:
        cmd_next()
    elif args.batch:
        cmd_batch(args.batch)
    elif args.entry:
        cmd_entry(args.entry, args.date)
    elif args.check:
        from check import check_all
        check_all()
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
