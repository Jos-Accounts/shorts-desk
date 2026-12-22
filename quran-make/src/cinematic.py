"""Cinematic style (matches the reference video the owner supplied on 2026-11-21).

- Real filmed scenes (Mixkit library, curated: no faces, nothing inappropriate), a new scene at phrase
  boundaries, fade through black between scenes, darkened grade + soft vignette, slow push-in.
- Quran text only, one phrase at a time (split at the pause marks), KFGQPC Uthmanic Hafs font,
  white with a soft shadow, low on the frame like a film subtitle. Ayah number ornament at ayah end.
- Phrase timing from Quran.com word-level timestamps for the exact audio file used.
- Last 2 s: surah, ayah and reciter credit in the same position.
"""
from __future__ import annotations

import csv
import re
import hashlib
import json
import os
import shutil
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
TAIL = 2.5            # silence after the recitation; the credit shows in the last 2 s
MIN_SCENE = 9.0       # a scene covers whole phrases and lasts at least this long (calm pacing)
MAX_SCENE = 16.0      # past this, a scene may also end mid-ayah (at a phrase)
XFADE = 1.0           # slow fade to / from black at each scene cut
SPEED = 0.7           # footage plays at 70 % speed (frames blended to 30 fps)
ZOOM = 1.035          # very slow push in / out over the whole scene
CALM_MAX = 2.9        # library `motion` (mean YDIF) above this is too restless
RESTLESS = re.compile(r"storm|thunder|time.?lapse|scary|spooky|halloween|meteor", re.I)
DARKEN = 0.72         # brightness multiplier (about 28 % darker) before the vignette
# Background set. Env QS_BACKGROUND overrides.
#  "mix"  (owner 2026-11-27): dark, relaxing, full colour. Scenes alternate between dark sea /
#         night landscapes and rain on a window / candle light; about 1 video in 4 gets one cat scene.
#  "dark" only clips whose library mood is dark or night.
#  "all"  the older theme-based mix of every mood.
#  "owner" (default; owner approved it in 16:9 on 2026-11-28, from their liked reels): only library mood "owner_dark" (real, dark, still
#         scenes: moon in clouds, lamp in a dark room, mosque at night, ...). Darkened about 25 % with a
#         vignette, slower footage, long scenes (one per ayah at most) joined by slow cross-fades, and a small
#         English translation line under the Arabic.
BACKGROUND = os.environ.get("QS_BACKGROUND", "owner")
DARK_MOODS = {"dark", "night"}
DARK_DARKEN = 0.85    # night footage is dark already; darken it less so stars and moonlight stay visible
MIX_POOLS = {"sea": {"darksea"}, "cozy": {"rainwindow", "candle"}, "cat": {"cat"}}
MIX_EXTRA = {"4166": "sea"}   # older "night" clips that are dark water, not plain sky
MIX_DARKEN = 0.66     # noticeably low brightness, colour and candle warmth kept (saturation not lowered)
MIX_CAT_EVERY = 4     # about one video in this many gets a cat scene
MIX_CALM_MAX = 5.0    # rain on glass, bokeh and candle flicker score high on YDIF but look calm
# 2026-11-30: owner pointed at Instagram @arabian_36 as the background look they want: real night
# weather at ground level (rain under street lamps, orange fog, dark clouds over city lights, dusk
# tree silhouettes). Those clips are library mood "arabian_night"; the older moon/mosque "owner_dark"
# pool stays in the library for already-posted videos. QS_OWNER_MOOD=owner_dark brings it back.
OWNER_MOOD = os.environ.get("QS_OWNER_MOOD", "arabian_night")
OWNER_DARKEN = 0.8   # 0.75 crushed the lower frame a little; 0.8 keeps the night look
OWNER_SPEED = 0.6     # footage at 60 % speed (slower still if the clip would otherwise have to loop)
OWNER_MIN_SCENE = 14.0
OWNER_MAX_SCENE = 30.0
OWNER_XFADE = 2.0     # slow cross-fade between scenes (no dip to black)
# Cross-fade curve (xfade progress P runs 1 -> 0). A plain linear fade left the old scene (a bright moon)
# as a ghost over the new one for most of the 2 s. Here the old scene is gone after 60 % of the fade while
# the new one comes in faster, so the two overlap only briefly (a slight dimming, no dip to black).
# Chroma planes (PLANE > 0) are mixed around their neutral 128 so the dimming never tints the picture.
_WA = "pow(clip((P-0.4)/0.6,0,1),1.5)"
_WB = "pow(clip((1-P)/0.75,0,1),0.7)"
XFADE_EXPR = f"if(PLANE,128+(A-128)*{_WA}+(B-128)*{_WB},A*{_WA}+B*{_WB})"
# Test-only overrides (for QA samples; unset in normal runs):
#  QS_DARKEN=0.88            brightness multiplier instead of the background's default
#  QS_MAX_SCENE=12           cut long passages into more scenes
#  QS_SCENES=4166@9,4102@2@0.7@5000,..  force the clip per scene: Mixkit id or file path,
#            then optional @source-offset s, @crop x position 0..1 (0.5 = centre), @colour temperature K
ENV_DARKEN = os.environ.get("QS_DARKEN")
FIRST_FADE_IN = 0.4   # the first second decides if people keep watching: start almost at once

ASPECTS = {"9x16": (1080, 1920), "16x9": (1920, 1080)}

# plan theme -> preferred library moods (falls back to every clip)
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
    """Library id -> file: Mixkit ids are bare numbers (mixkit_<id>.mp4); others (pexels_<id>) are the file stem."""
    return FOOTAGE / (f"mixkit_{clip_id}.mp4" if clip_id.isdigit() else f"{clip_id}.mp4")


def library() -> list[dict]:
    with LIBRARY.open(encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if clip_file(r["id"]).exists()
                and r.get("motion") and float(r["motion"]) <= calm_max(r) and not RESTLESS.search(r["title"])]
    if not rows:
        raise SystemExit("no footage in assets/footage (run: python src/mixkit.py download)")
    return rows


def pick_mix(rows: list[dict], entry_id: str, n: int) -> list[Path] | None:
    """Alternate sea / cozy (rain window, candle) scenes; maybe one cat scene. None if a pool is empty."""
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
        kinds[1 + (seed >> 16) % (n - 1)] = "cat"   # never the opening scene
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
    """Owner style: different owner_dark clips in a fixed order per plan row."""
    pool = [r for r in rows if r["mood"] == OWNER_MOOD]
    if not pool:
        raise SystemExit(f"no '{OWNER_MOOD}' clips in assets/footage/library.csv")
    pool.sort(key=lambda r: hashlib.sha256(f"owner:{entry_id}:{r['id']}".encode()).hexdigest())
    return [clip_file(pool[i % len(pool)]["id"]) for i in range(n)]


def pick_scenes(entry_id: str, theme: str, n: int) -> list[Path]:
    rows = library()
    if BACKGROUND == "owner":
        return pick_owner(rows, entry_id, n)
    rows = [r for r in rows if r["mood"] != OWNER_MOOD]   # owner clips only in owner mode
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


def scene_clip(src: Path, seconds: float, out: Path, w: int, h: int, zoom_in: bool,
               fade_in: float, fade_out: float, seed: int, offset: float | None = None,
               xpos: float | None = None, temp: float | None = None) -> Path:
    """Crop to the frame, grade darker, slow push (smooth per-frame scale), fade from/to black."""
    src_len = duration_of(src)
    speed = SPEED
    if BACKGROUND == "owner":   # slow, and never loop (a loop is a visible jump)
        speed = max(0.35, min(OWNER_SPEED, (src_len - 0.6) / seconds))
    need = seconds * speed                      # source seconds consumed at slowed speed
    usable = max(0.0, src_len - need - 0.5)
    if offset is None:
        offset = 0.5 + (seed % 1000) / 1000 * usable if usable > 0 else 0.0
    loop = ["-stream_loop", "-1"] if src_len < need + 0.6 else []
    z0, z1 = (1.0, ZOOM) if zoom_in else (ZOOM, 1.0)
    dk = float(ENV_DARKEN) if ENV_DARKEN else {"dark": DARK_DARKEN, "mix": MIX_DARKEN,
                                                "owner": OWNER_DARKEN}.get(BACKGROUND, DARKEN)
    sat = 1.0 if BACKGROUND == "mix" else 0.95
    xcrop = f":x='(iw-{w})*{xpos}'" if xpos is not None else ""
    warm = f"colortemperature=temperature={temp:.0f}," if temp else ""
    zexpr = f"({z0}+({z1}-{z0})*t/{seconds:.3f})"
    vf = (f"setpts=PTS/{speed},scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h}{xcrop},"
          f"scale=w='ceil({w}*{zexpr}/2)*2':h='ceil({h}*{zexpr}/2)*2':eval=frame:flags=bicubic,"
          f"crop={w}:{h},minterpolate=fps={FPS}:mi_mode=blend,"
          f"{warm}eq=contrast=1.08:saturation={sat}:gamma=0.95,"
          "curves=all='0/0 0.25/0.19 0.6/0.62 1/0.97',"
          f"colorchannelmixer={dk}:0:0:0:0:{dk}:0:0:0:0:{dk}:0,"
          "vignette=angle=PI/5,"
          + (f"fade=t=in:st=0:d={fade_in:.2f}," if fade_in > 0 else "")
          + (f"fade=t=out:st={seconds - fade_out:.3f}:d={fade_out:.2f}," if fade_out > 0 else "") +
          "format=yuv420p")
    run([ffmpeg_bin(), "-y", "-v", "error", *loop, "-ss", f"{offset:.2f}", "-i", str(src), "-an",
         "-t", f"{seconds:.3f}", "-vf", vf, "-c:v", "libx264", "-preset", "medium", "-crf", "17",
         "-r", str(FPS), str(out)])
    return out


def text_shade(out: Path, w: int, h: int, layout: str | None = None) -> Path:
    """Soft dark band behind the text (bottom of the frame), so bright footage never fights the letters."""
    from PIL import Image
    cy = render.phrase_layout(w, h, layout)["cy"]
    top, peak = cy - int(h * 0.22), 120          # band starts well above the text and darkens downwards
    col = Image.new("RGBA", (1, h), (0, 0, 0, 0))
    for y in range(max(0, top), h):
        x = min(1.0, (y - top) / max(1, cy - top))
        col.putpixel((0, y), (0, 0, 0, int(peak * x * x * (3 - 2 * x))))  # smoothstep to the text line
    col.resize((w, h), Image.NEAREST).save(out)
    return out


def build_timeline(ayat_words: list[list[str]], segs: list[list[tuple[int, int, int]]],
                   durs: list[float], max_chars: int) -> list[dict]:
    """Phrases with start/end in seconds on the video timeline. Each phrase shows from the start of its
    first word until the next phrase starts (the last one until the recitation ends)."""
    out, t0 = [], 0.0
    for ai, (words, sg, d) in enumerate(zip(ayat_words, segs, durs)):
        starts = {pos: s / 1000 for pos, s, _ in sg}
        ends = {pos: e / 1000 for pos, _, e in sg}
        gaps = [max(0.0, starts.get(i + 2, 0) - ends.get(i + 1, 0)) if (i + 2) in starts and (i + 1) in ends else 0.0
                for i in range(len(words))]
        for a, b in quran_com.phrases(words, max_chars, gaps):
            # word positions are 1-based; fall back to a proportional position if a word has no timing
            st = starts.get(a + 1)
            timed = st is not None
            if st is None:
                st = d * a / len(words)
            text = " ".join(words[a:b]).replace("۞ ", "").replace("۞ ", "")  # hizb marker: not shown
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
    """Few, long scenes: cut where a new ayah starts (at least MIN_SCENE after the last cut); inside a
    long ayah, cut at a phrase only once the scene has run MAX_SCENE."""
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
    cuts = [round(c * FPS) / FPS for c in cuts]   # whole frames, so concatenated scenes do not drift
    return list(zip(cuts[:-1], cuts[1:]))


def make(entry: dict, out_dir: Path, date_label: str, aspect: str = "16x9") -> Path:
    from make_video import build_audio, build_caption  # shared helpers (loudnorm, caption format)
    w, h = ASPECTS[aspect]
    surah, a1 = int(entry["surah"]), int(entry["ayah_start"])
    a2 = int(entry["ayah_end"] or a1)
    rkey = entry["reciter"]
    reciter = dict(RECITERS[rkey])

    ayat = [fetch_ayah(surah, a) for a in range(a1, a2 + 1)]          # alquran.cloud: caption + check
    qpc = [quran_com.qpc_text(surah, a) for a in range(a1, a2 + 1)]    # quran.com: on-screen text
    rec = [quran_com.recitation(rkey, surah, a) for a in range(a1, a2 + 1)]
    audio_files = [quran_com.fetch_audio(rkey, surah, a) for a in range(a1, a2 + 1)]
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
    max_chars = 30 if h > w else 40   # base letters per phrase before a long phrase is split
    if BACKGROUND == "owner" and w > h:
        max_chars = 80   # the 16:9 line has room: whole short ayat on one line (no "eleven" cut in two)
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

    # scenes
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
        extra = OWNER_XFADE if owner and i < last else 0.0   # overlap that the cross-fade eats
        seg_files.append(scene_clip(clip, e - s + extra, work / f"scene_{i:02d}.mp4", w, h, zoom_in=(i % 2 == 0),
                                    fade_in=fin, fade_out=fout, seed=seed >> (i * 8), **opts[i]))
    bg = work / "bg.mp4"
    if owner and len(seg_files) > 1:
        # scene i+1 fades in over the first OWNER_XFADE s after its cut, over scene i's extra tail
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

    # overlay phrases + credit
    cmd = [ffmpeg_bin(), "-y", "-v", "error", "-i", str(bg), "-i", str(audio)]
    shade = text_shade(work / "shade.png", w, h, lay)
    # English line: one card per ayah, on screen from the ayah's first phrase to its last phrase's end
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
