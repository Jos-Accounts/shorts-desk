from __future__ import annotations

import csv
import re
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402
from common import CACHE, FPS, MAX_DURATION, MIN_DURATION, RECITERS, duration_of, ffmpeg_bin, run  # noqa: E402
import quran_com  # noqa: E402
import render  # noqa: E402
from fetch_text import fetch_ayah  # noqa: E402

LIBRARY = common.ASSETS / "footage" / "library.csv"
FOOTAGE = common.ASSETS / "footage"
WORK = CACHE / "work"
TAIL = 2.5
MIN_SCENE = 9.0
MAX_SCENE = 16.0
XFADE = 1.0
SPEED = 0.7
SLOW = 0.75
SOURCE_CAP = 24
ZOOM = 1.035
CALM_MAX = 2.9
RESTLESS = re.compile(r"storm|thunder|time.?lapse|scary|spooky|halloween|meteor", re.I)
DARKEN = 0.72
BACKGROUND = os.environ.get("QS_BACKGROUND", "owner")
DARK_MOODS = {"dark", "night"}
DARK_DARKEN = 0.85
MIX_POOLS = {"sea": {"darksea"}, "cozy": {"rainwindow", "candle"}, "cat": {"cat"}}
MIX_EXTRA = {"4166": "sea"}
MIX_DARKEN = 0.66
MIX_CAT_EVERY = 4
MIX_CALM_MAX = 5.0
OWNER_MOOD = os.environ.get("QS_OWNER_MOOD", "arabian_night")
OWNER_DARKEN = 0.8
OWNER_SPEED = 0.6
OWNER_MIN_SCENE = 14.0
OWNER_MAX_SCENE = 30.0
OWNER_XFADE = 2.0
_WA = "pow(clip((P-0.4)/0.6,0,1),1.5)"
_WB = "pow(clip((1-P)/0.75,0,1),0.7)"
XFADE_EXPR = f"if(PLANE,128+(A-128)*{_WA}+(B-128)*{_WB},A*{_WA}+B*{_WB})"
ENV_DARKEN = os.environ.get("QS_DARKEN")
FIRST_FADE_IN = 0.4

ASPECTS = {"9x16": (1080, 1920), "16x9": (1920, 1080)}

THEME_MOODS = {
    "hope": ["sunrise", "golden", "sky"], "forgiveness": ["rain", "night", "water"],
    "patience": ["desert", "golden", "mountain"], "mercy": ["water", "sky", "golden"],
    "hereafter": ["night", "sky", "mountain"], "gratitude": ["golden", "nature", "water"],
    "trust": ["mountain", "night", "sky"], "jumuah": ["golden", "sunrise", "night"],
}


def calm_max(r: dict) -> float:
    mix_moods = set().union(*MIX_POOLS.values()) - {"darksea"}
    return MIX_CALM_MAX if BACKGROUND == "mix" and r["mood"] in mix_moods else CALM_MAX


def clip_file(clip_id: str) -> Path:
    return FOOTAGE / (f"mixkit_{clip_id}.mp4" if clip_id.isdigit() else f"{clip_id}.mp4")


def library() -> list[dict]:
    with LIBRARY.open(encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if clip_file(r["id"]).exists()
                and r.get("motion") and float(r["motion"]) <= calm_max(r) and not RESTLESS.search(r["title"])]
    if not rows:
        raise SystemExit("no footage in assets/footage (run: python src/mixkit.py download)")
    return rows


def pick_mix(rows: list[dict], entry_id: str, n: int) -> list[Path] | None:
    pools = {k: [r for r in rows if r["mood"] in moods or MIX_EXTRA.get(r["id"]) == k]
             for k, moods in MIX_POOLS.items()}
    if not pools["sea"] or not pools["cozy"]:
        return None
    seed = int(hashlib.sha256(f"mix:{entry_id}".encode()).hexdigest(), 16)
    for k in pools:
        pools[k].sort(key=lambda r: hashlib.sha256(f"{seed}:{r['id']}".encode()).hexdigest())
    first = ("sea", "cozy")[seed % 2]
    kinds = [first if i % 2 == 0 else ("cozy" if first == "sea" else "sea") for i in range(n)]
    if pools["cat"] and n >= 2 and (seed >> 8) % MIX_CAT_EVERY == 0:
        kinds[1 + (seed >> 16) % (n - 1)] = "cat"
    used = {k: 0 for k in pools}
    out = []
    for k in kinds:
        out.append(clip_file(pools[k][used[k] % len(pools[k])]["id"]))
        used[k] += 1
    return out


def forced_scenes(n: int) -> list[tuple[Path, dict]] | None:
    spec = os.environ.get("QS_SCENES")
    if not spec:
        return None
    out = []
    for tok in spec.split(","):
        name, *opt = tok.strip().split("@")
        path = clip_file(name) if clip_file(name).exists() else Path(name)
        if not path.exists():
            raise SystemExit(f"QS_SCENES: no file {path}")
        opt = [float(o) if o else None for o in opt] + [None] * 3
        out.append((path, {"offset": opt[0], "xpos": opt[1], "temp": opt[2]}))
    return [out[i % len(out)] for i in range(n)]


def pick_owner(rows: list[dict], entry_id: str, n: int) -> list[Path]:
    pool = [r for r in rows if r["mood"] == OWNER_MOOD]
    if not pool:
        raise SystemExit(f"no '{OWNER_MOOD}' clips in assets/footage/library.csv")
    pool.sort(key=lambda r: hashlib.sha256(f"owner:{entry_id}:{r['id']}".encode()).hexdigest())
    return [clip_file(pool[i % len(pool)]["id"]) for i in range(n)]


def pick_scenes(entry_id: str, theme: str, n: int) -> list[Path]:
    rows = library()
    if BACKGROUND == "owner":
        return pick_owner(rows, entry_id, n)
    rows = [r for r in rows if r["mood"] != OWNER_MOOD]
    if BACKGROUND == "mix":
        picked = pick_mix(rows, entry_id, n)
        if picked:
            return picked
    if BACKGROUND == "dark":
        dark = [r for r in rows if r["mood"] in DARK_MOODS]
        if len(dark) >= 3:
            rows = dark
    moods = THEME_MOODS.get(theme, [])
    pref = [r for r in rows if r["mood"] in moods]
    rest = [r for r in rows if r not in pref]
    seed = int(hashlib.sha256(f"{entry_id}:{theme}".encode()).hexdigest(), 16)
    def shuffled(xs):
        return sorted(xs, key=lambda r: hashlib.sha256(f"{seed}:{r['id']}".encode()).hexdigest())
    order = shuffled(pref) + shuffled(rest)
    return [clip_file(order[i % len(order)]["id"]) for i in range(n)]


def smooth_clip(src: Path) -> Path:
    """The background clip once at real 60 fps (motion interpolation, a little slower than filmed).
    Blending frames instead looked heavy and ghosted, so every output frame is its own picture."""
    out = src.parent / "smooth" / src.name
    if out.exists():
        return out
    out.parent.mkdir(exist_ok=True)
    tmp = out.with_name(out.stem + ".part.mp4")
    repo = os.environ.get("GITHUB_REPOSITORY")
    if repo:  # on GitHub the conversion takes long: take the ready copy when there is one
        url = f"https://github.com/{repo}/releases/download/footage-smooth/{src.name}"
        if subprocess.run(["curl", "-fsSL", "--retry", "3", "-o", str(tmp), url]).returncode == 0:
            tmp.replace(out)
            return out
    run([ffmpeg_bin(), "-y", "-v", "error", "-t", f"{SOURCE_CAP}", "-i", str(src), "-an", "-vf",
         "scale=1920:1080:force_original_aspect_ratio=increase:flags=lanczos,crop=1920:1080,"
         f"setpts=PTS/{SLOW},minterpolate=fps={FPS}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1,"
         "format=yuv420p", "-c:v", "libx264", "-preset", "medium", "-crf", "16", str(tmp)])
    tmp.replace(out)
    return out


def long_enough(src: Path, seconds: float, out: Path) -> Path:
    """A clip shorter than its scene: repeat it with a soft cross-fade (no jump, no stretched frames)."""
    length = duration_of(src)
    if length >= seconds + 0.2:
        return src
    fade = 1.5
    n = int((seconds + 0.2 - length) // (length - fade)) + 2
    graph, cur = [], "0:v"
    for i in range(1, n):
        graph.append(f"[{cur}][{i}:v]xfade=transition=fade:duration={fade}:offset={i * (length - fade):.3f}[x{i}]")
        cur = f"x{i}"
    run([ffmpeg_bin(), "-y", "-v", "error", *(["-i", str(src)] * n), "-filter_complex", ";".join(graph),
         "-map", f"[{cur}]", "-an", "-c:v", "libx264", "-preset", "medium", "-crf", "15", str(out)])
    return out


def scene_clip(src: Path, seconds: float, out: Path, w: int, h: int, zoom_in: bool,
               fade_in: float, fade_out: float, seed: int, offset: float | None = None,
               xpos: float | None = None, temp: float | None = None) -> Path:
    src = long_enough(smooth_clip(src), seconds, out.with_name(f"{out.stem}_long.mp4"))
    src_len = duration_of(src)
    usable = max(0.0, src_len - seconds - 0.2)
    if offset is None:
        offset = (seed % 1000) / 1000 * usable
    dk = float(ENV_DARKEN) if ENV_DARKEN else {"dark": DARK_DARKEN, "mix": MIX_DARKEN,
                                                "owner": OWNER_DARKEN}.get(BACKGROUND, DARKEN)
    sat = 1.0 if BACKGROUND == "mix" else 0.95
    xcrop = f":x='(iw-{w})*{xpos}'" if xpos is not None else ""
    warm = f"colortemperature=temperature={temp:.0f}," if temp else ""
    vf = (f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h}{xcrop},"
          f"fps={FPS},{warm}eq=contrast=1.08:saturation={sat}:gamma=0.95,"
          "curves=all='0/0 0.25/0.19 0.6/0.62 1/0.97',"
          f"colorchannelmixer={dk}:0:0:0:0:{dk}:0:0:0:0:{dk}:0,"
          "vignette=angle=PI/5,"
          + (f"fade=t=in:st=0:d={fade_in:.2f}," if fade_in > 0 else "")
          + (f"fade=t=out:st={seconds - fade_out:.3f}:d={fade_out:.2f}," if fade_out > 0 else "") +
          "format=yuv420p")
    run([ffmpeg_bin(), "-y", "-v", "error", "-ss", f"{offset:.2f}", "-i", str(src), "-an",
         "-t", f"{seconds:.3f}", "-vf", vf, "-c:v", "libx264", "-preset", "medium", "-crf", "17",
         "-r", str(FPS), str(out)])
    return out


def text_shade(out: Path, w: int, h: int, layout: str | None = None) -> Path:
    from PIL import Image
    cy = render.phrase_layout(w, h, layout)["cy"]
    top, peak = cy - int(h * 0.22), 120
    col = Image.new("RGBA", (1, h), (0, 0, 0, 0))
    for y in range(max(0, top), h):
        x = min(1.0, (y - top) / max(1, cy - top))
        col.putpixel((0, y), (0, 0, 0, int(peak * x * x * (3 - 2 * x))))
    col.resize((w, h), Image.NEAREST).save(out)
    return out


def build_timeline(ayat_words: list[list[str]], segs: list[list[tuple[int, int, int]]],
                   durs: list[float], max_chars: int) -> list[dict]:
    out, t0 = [], 0.0
    for ai, (words, sg, d) in enumerate(zip(ayat_words, segs, durs)):
        starts = {pos: s / 1000 for pos, s, _ in sg}
        ends = {pos: e / 1000 for pos, _, e in sg}
        gaps = [max(0.0, starts.get(i + 2, 0) - ends.get(i + 1, 0)) if (i + 2) in starts and (i + 1) in ends else 0.0
                for i in range(len(words))]
        for a, b in quran_com.phrases(words, max_chars, gaps):
            st = starts.get(a + 1)
            timed = st is not None
            if st is None:
                st = d * a / len(words)
            text = " ".join(words[a:b]).replace("۞ ", "").replace("۞ ", "")
            out.append({"ayah_index": ai, "words": (a, b), "text": text,
                        "start": t0 + st, "timed": timed})
        t0 += d
    total_speech = t0
    if out:
        out[0]["start"] = 0.0
    for i, p in enumerate(out):
        p["end"] = out[i + 1]["start"] if i + 1 < len(out) else total_speech
    return out


def group_scenes(phrases: list[dict], total: float) -> list[tuple[float, float]]:
    min_scene, max_scene = (OWNER_MIN_SCENE, OWNER_MAX_SCENE) if BACKGROUND == "owner" else (MIN_SCENE, MAX_SCENE)
    max_scene = float(os.environ.get("QS_MAX_SCENE", max_scene))
    cuts = [0.0]
    for prev, p in zip(phrases, phrases[1:]):
        new_ayah = p["ayah_index"] != prev["ayah_index"]
        run_len = p["start"] - cuts[-1]
        if (new_ayah and run_len >= min_scene) or run_len >= max_scene:
            cuts.append(p["start"])
    if total - cuts[-1] < min_scene and len(cuts) > 1:
        cuts.pop()
    cuts.append(total)
    cuts = [round(c * FPS) / FPS for c in cuts]
    return list(zip(cuts[:-1], cuts[1:]))


def trim_lead(audio: Path, rec: tuple) -> tuple[Path, tuple]:
    """Some recitation files open with over a second of silence: keep a quarter second, move the word times."""
    log = subprocess.run([ffmpeg_bin(), "-hide_banner", "-nostats", "-i", str(audio), "-af",
                          "silencedetect=noise=-40dB:d=0.1", "-f", "null", "-"],
                         capture_output=True, text=True, encoding="utf-8", errors="replace").stderr
    m = re.search(r"silence_start: (-?[0-9.]+)[\s\S]*?silence_end: ([0-9.]+)", log)
    if not m or float(m[1]) > 0.3 or float(m[2]) <= 0.4:
        return audio, rec
    cut = float(m[2]) - 0.25
    out = CACHE / "trim" / audio.parent.name / f"{audio.stem}.wav"
    out.parent.mkdir(parents=True, exist_ok=True)
    run([ffmpeg_bin(), "-y", "-v", "error", "-i", str(audio), "-af",
         f"atrim=start={cut:.3f},asetpts=PTS-STARTPTS", "-c:a", "pcm_s16le", str(out)])
    ms = round(cut * 1000)
    return out, (rec[0], [(p, max(0, a - ms), max(0, b - ms)) for p, a, b in rec[1]], rec[2])


def make(entry: dict, out_dir: Path, date_label: str, aspect: str = "16x9") -> Path:
    from make_video import build_audio, build_caption
    w, h = ASPECTS[aspect]
    surah, a1 = int(entry["surah"]), int(entry["ayah_start"])
    a2 = int(entry["ayah_end"] or a1)
    rkey = entry["reciter"]
    reciter = dict(RECITERS[rkey])

    ayat = [fetch_ayah(surah, a) for a in range(a1, a2 + 1)]
    qpc = [quran_com.qpc_text(surah, a) for a in range(a1, a2 + 1)]
    rec = [quran_com.recitation(rkey, surah, a) for a in range(a1, a2 + 1)]
    audio_files = [quran_com.fetch_audio(rkey, surah, a) for a in range(a1, a2 + 1)]
    audio_files[0], rec[0] = trim_lead(audio_files[0], rec[0])
    durs = [duration_of(f) for f in audio_files]
    speech = sum(durs)
    total = max(MIN_DURATION, speech + TAIL)
    if total > MAX_DURATION:
        raise SystemExit(f"entry {entry['id']} too long: {total:.1f}s")

    words = [quran_com.words_of(t) for t, _ in qpc]
    for ws, (_, sg, _) in zip(words, rec):
        n_timed = max((p for p, _, _ in sg), default=0)
        if sg and n_timed != len(ws):
            print(f"warning: {len(ws)} words but {n_timed} timed words; untimed words use proportional timing")
    max_chars = 30 if h > w else 40
    if BACKGROUND == "owner" and w > h:
        max_chars = 80
    phrases = build_timeline(words, [s for _, s, _ in rec], durs, max_chars)

    tag = f"{entry['id']}_{surah}-{a1}-{a2}_{aspect}"
    work = WORK / tag
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)

    lay = "owner" if BACKGROUND == "owner" else None
    cards = render.render_phrases([p["text"] for p in phrases], work, w, h, layout=lay)
    english = render.render_english([a["english"] for a in ayat], work, w, h) if lay else []
    ref = f"{a1}" if a1 == a2 else f"{a1}-{a2}"
    surah_ar = ayat[0]["surah_name_ar"]
    import re
    surah_ar = "سورة " + re.sub(r"^سُورَةُ\s*", "", surah_ar)
    credit = render.render_credit_line(f"{surah_ar} · {reciter['name_ar']}",
                                       f"{ayat[0]['surah_name_en']} {surah}:{ref}  ·  {reciter['name']}",
                                       work / "credit.png", w, h, layout=lay)

    spans = group_scenes(phrases, total)
    forced = forced_scenes(len(spans))
    clips = [c for c, _ in forced] if forced else pick_scenes(entry["id"], entry["theme"], len(spans))
    opts = [o for _, o in forced] if forced else [{}] * len(spans)
    seed = int(hashlib.sha256(entry["id"].encode()).hexdigest(), 16)
    seg_files = []
    owner = BACKGROUND == "owner"
    last = len(spans) - 1
    for i, ((s, e), clip) in enumerate(zip(spans, clips)):
        fin = FIRST_FADE_IN if i == 0 else (0.0 if owner else XFADE)
        fout = 0.8 if i == last else (0.0 if owner else XFADE)
        extra = OWNER_XFADE if owner and i < last else 0.0
        seg_files.append(scene_clip(clip, e - s + extra, work / f"scene_{i:02d}.mp4", w, h, zoom_in=(i % 2 == 0),
                                    fade_in=fin, fade_out=fout, seed=seed >> (i * 8), **opts[i]))
    bg = work / "bg.mp4"
    if owner and len(seg_files) > 1:
        ins, parts, cur = [], [], "0:v"
        for f in seg_files:
            ins += ["-i", f.name]
        for i in range(1, len(seg_files)):
            parts.append(f"[{cur}][{i}:v]xfade=transition=custom:expr='{XFADE_EXPR}':duration={OWNER_XFADE}"
                         f":offset={spans[i][0]:.3f}[x{i}]")
            cur = f"x{i}"
        run([ffmpeg_bin(), "-y", "-v", "error", *ins, "-filter_complex", ";".join(parts), "-map", f"[{cur}]",
             "-r", str(FPS), "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p", bg.name],
            cwd=str(work))
    else:
        lst = work / "scenes.txt"
        lst.write_text("".join(f"file '{p.name}'\n" for p in seg_files), encoding="utf-8")
        run([ffmpeg_bin(), "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst.name, "-c", "copy", bg.name],
            cwd=str(work))

    audio = build_audio(audio_files, total, work / "audio.wav")

    cmd = [ffmpeg_bin(), "-y", "-v", "error", "-i", str(bg), "-i", str(audio)]
    shade = text_shade(work / "shade.png", w, h, lay)
    en_windows = []
    for ai in range(len(english)):
        ps = [p for p in phrases if p["ayah_index"] == ai]
        en_windows.append((ps[0]["start"], ps[-1]["end"]))
    overlays = cards + english + [credit]
    for c in overlays:
        cmd += ["-loop", "1", "-framerate", str(FPS), "-t", f"{total:.3f}", "-i", str(c)]
    fade = 0.5
    windows = [(p["start"], p["end"]) for p in phrases] + en_windows + [(total - 2.0, total)]
    cmd += ["-loop", "1", "-framerate", str(FPS), "-t", f"{total:.3f}", "-i", str(shade)]
    parts, label = [f"[0:v][{len(windows) + 2}:v]overlay=0:0[sh]"], "sh"
    for i, (s, e) in enumerate(windows):
        k = i + 2
        last = i == len(windows) - 1
        fo = total - 0.45 if last else e - fade
        parts.append(f"[{k}:v]format=rgba,fade=t=in:st={s:.3f}:d={fade}:alpha=1,"
                     f"fade=t=out:st={max(s + fade, fo):.3f}:d={0.4 if last else fade}:alpha=1[t{i}]")
        parts.append(f"[{label}][t{i}]overlay=0:0:enable='between(t,{s:.3f},{e:.3f})'[v{i}]")
        label = f"v{i}"
    out_dir.mkdir(parents=True, exist_ok=True)
    video = out_dir / "video.mp4"
    cmd += ["-filter_complex", ";".join(parts), "-map", f"[{label}]", "-map", "1:a", "-t", f"{total:.3f}",
            "-r", str(FPS), "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
            "-profile:v", "high", "-movflags", "+faststart", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
            str(video)]
    run(cmd)

    run([ffmpeg_bin(), "-y", "-v", "error", "-ss", f"{min(2.0, phrases[0]['end'] - 0.3):.2f}", "-i", str(video),
         "-frames:v", "1", "-q:v", "3", str(out_dir / "cover.jpg")])
    qa = out_dir / "qa_frames"
    qa.mkdir(exist_ok=True)
    mids = [(p["start"] + p["end"]) / 2 for p in phrases]
    picks = [mids[0], mids[len(mids) // 2], mids[-1], total - 1.0]
    for i, ts in enumerate(picks, 1):
        run([ffmpeg_bin(), "-y", "-v", "error", "-ss", f"{ts:.2f}", "-i", str(video), "-frames:v", "1",
             str(qa / f"f{i}.png")])
    common.make_qa_sheet(qa)

    (out_dir / "caption.txt").write_text(build_caption(entry, ayat, reciter), encoding="utf-8")
    starts, t = [], 0.0
    for d in durs:
        starts.append((t, t + d))
        t += d
    with LIBRARY.open(encoding="utf-8") as f:
        lib = {clip_file(r["id"]).name: r for r in csv.DictReader(f)}
    source = {
        "plan_id": entry["id"], "date_label": date_label, "style": "cinematic", "aspect": aspect,
        "background": BACKGROUND,
        "size": [w, h], "surah": surah, "ayah_start": a1, "ayah_end": a2, "theme": entry["theme"],
        "kind": entry["kind"],
        "reciter": {"key": rkey, "name": reciter["name"], "quran_com_recitation": common.QURAN_COM_RECITATION.get(rkey)},
        "audio": [{"ayah": a["ayah"], "url": r[0], "file": f.name, "seconds": round(d, 3),
                   "start": round(s, 3), "end": round(e, 3)}
                  for a, r, f, d, (s, e) in zip(ayat, rec, audio_files, durs, starts)],
        "phrases": [{"text": p["text"], "ayah": a1 + p["ayah_index"], "start": round(p["start"], 3),
                     "end": round(p["end"], 3), "word_timed": p["timed"]} for p in phrases],
        "scenes": [{"start": round(s, 3), "end": round(e, 3), "file": c.name,
                    **{k: lib.get(c.name, {}).get(k, "") for k in ("source", "license")}}
                   for (s, e), c in zip(spans, clips)],
        "duration": round(total, 3),
        "texts": [{"ayah": a["ayah"], "arabic": a["arabic"], "arabic_api": a["arabic_api"],
                   "basmala_removed": a["basmala_removed"], "english": a["english"], "qpc_hafs": q[0],
                   "api_raw": a["raw"], "qpc_raw": q[1], "recitation_raw": r[2]}
                  for a, q, r in zip(ayat, qpc, rec)],
        "sources": {"text": "api.alquran.cloud (quran-uthmani, en.sahih) and api.quran.com v4 (qpc_hafs)",
                    "audio": ("cut from a long recording, word timings from Whisper alignment (src/local_reciter.py)"
                  if rkey in common.LOCAL_RECITERS else "verses.quran.com per-ayah files with Quran.com word timings"),
                    "footage": "see scenes[].source and scenes[].license", "license_note": "See docs/SOURCES.md"},
    }
    (out_dir / "source.json").write_text(json.dumps(source, ensure_ascii=False, indent=2), encoding="utf-8")
    print("built", out_dir, f"{total:.2f}s", f"{len(phrases)} phrases", f"{len(spans)} scenes")
    return out_dir
