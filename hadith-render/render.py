#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HERE = ROOT / "hadith-render"
W, H, FPS = 1080, 1920, 30
LEAD = 1.5
PAUSE = 0.6
TAIL = 4.0
TOP = 1010
FADE = (930, 1010)


def run(cmd: list, **kw) -> bytes:
    return subprocess.run(cmd, check=True, capture_output=True, **kw).stdout


def duration(path: Path) -> float:
    return float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)]))


def script_lines(data: dict) -> list[list[tuple[str, float, float]]]:
    al = data["alignment"]
    lines, words, word, start, end, tag = [], [], "", 0.0, 0.0, False
    for ch, s, e in zip(al["characters"], al["character_start_times_seconds"], al["character_end_times_seconds"]):
        if ch == "[":
            tag = True
        elif ch == "]":
            tag = False
        elif not tag:
            if ch.isspace():
                if word:
                    words.append((word, start, end))
                    word = ""
                if ch == "\n" and words:
                    lines.append(words)
                    words = []
            else:
                if not word:
                    start = s
                word, end = word + ch, e
    if word:
        words.append((word, start, end))
    if words:
        lines.append(words)
    return lines


def timeline(lines: list, pause: float) -> tuple[list, list]:
    cuts, delays = [0.0], []
    for i, line in enumerate(lines):
        delays.append(LEAD + i * pause)
        if i:
            cuts.append((lines[i - 1][-1][2] + line[0][1]) / 2)
    return cuts, delays


def chunks(words: list, size: int = 5) -> list[list]:
    out, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) >= size or (len(cur) >= 2 and re.search(r"[.،,:…؟!]$", w[0])):
            out.append(cur)
            cur = []
    if cur:
        if out and len(cur) == 1 and len(out[-1]) < size + 1:
            out[-1] += cur
        else:
            out.append(cur)
    return out


def scenes(meta: dict, lines: list, delays: list, total: float) -> list[dict]:
    out = []
    for i, line in enumerate(lines):
        info = meta["lines"][i]
        parts = chunks(line)
        for j, part in enumerate(parts):
            out.append({"at": part[0][1] + delays[i] - 0.1, "label": info.get("label", ""),
                        "en": info.get("en", ""),
                        "accent": meta.get("accent", []),
                        "words": [[w, s + delays[i]] for w, s, _ in part]})
    for a, b in zip(out, out[1:]):
        a["end"] = b["at"]
    out[-1]["end"] = total
    return out


def spaced_voice(voice: Path, cuts: list, delays: list, total: float, out: Path) -> None:
    n = len(cuts)
    graph = f"[1:a]asplit={n}" + "".join(f"[s{i}]" for i in range(n)) + ";"
    for i in range(n):
        end = f":end={cuts[i + 1]}" if i + 1 < n else ""
        at = int(round((cuts[i] + delays[i]) * 1000))
        graph += f"[s{i}]atrim=start={cuts[i]}{end},asetpts=PTS-STARTPTS,adelay={at}:all=1[d{i}];"
    graph += "[0:a]" + "".join(f"[d{i}]" for i in range(n)) + f"amix=inputs={n + 1}:normalize=0:duration=first[a]"
    run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-f", "lavfi", "-t", str(total), "-i", "anullsrc=r=44100:cl=mono",
         "-i", str(voice), "-filter_complex", graph, "-map", "[a]", str(out)])


def own_scene(pictures: list[Path], starts: list[float], total: float, out: Path) -> None:
    mix = 0.8
    cmd, graph, ends = ["ffmpeg", "-v", "error", "-nostdin", "-y"], "", starts[1:] + [total]
    for i, (pic, a, b) in enumerate(zip(pictures, starts, ends)):
        length = b - a + (mix if i + 1 < len(pictures) else 0)
        still = pic.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")
        cmd += (["-loop", "1", "-framerate", str(FPS)] if still else ["-stream_loop", "-1"]) + ["-t", f"{length:.3f}", "-i", str(pic)]
        n = max(1, int(length * FPS))
        move = (f"scale={W * 2}:{H * 2}:force_original_aspect_ratio=increase:flags=lanczos,crop={W * 2}:{H * 2},"
                f"zoompan=z='1+0.09*on/{n}':x='(iw-iw/zoom)/2':y='(ih-ih/zoom)*0.75':d=1:s={W}x{H}:fps={FPS}" if still else
                f"fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}")
        graph += f"[{i}:v]{move},setsar=1,trim=duration={length:.3f},setpts=PTS-STARTPTS,format=gbrp[p{i}];"
    last, at = "p0", 0.0
    for i in range(1, len(pictures)):
        at = starts[i] - starts[0]
        graph += f"[{last}][p{i}]xfade=transition=fade:duration={mix}:offset={at:.3f}[x{i}];"
        last = f"x{i}"
    graph += (f"[{last}]split[pic][top];[top]crop={W}:160:0:{TOP - 200},scale=1:1:flags=area,scale={W}:{TOP + 160}:flags=neighbor,"
              f"lutrgb=r='val*0.75+62':g='val*0.75+56':b='val*0.75+46'[sky];"
              f"color=white:s={W}x{TOP + 160}:r={FPS},format=gray,geq=lum='255*clip(({TOP + 160}-Y)/420,0,1)':enable='eq(n,0)',"
              f"trim=end_frame=1,loop=-1:1:0,setpts=N/{FPS}/TB[mask];"
              f"[sky][mask]alphamerge[cover];[pic][cover]overlay=0:0:format=gbrp:shortest=1,format=yuv420p[v]")
    run(cmd + ["-filter_complex", graph, "-map", "[v]", "-t", str(total), "-c:v", "libx264", "-preset", "veryfast", "-crf", "14", str(out)])


def loudness(path: Path) -> float:
    err = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-i", str(path), "-vn", "-af", "volumedetect", "-f", "null", "-"],
                         check=True, capture_output=True, text=True).stderr
    return float(re.search(r"mean_volume: (-?[\d.]+)", err).group(1))


def check_sound(video: Path, voice: Path) -> None:
    if loudness(video) < loudness(voice) - 6:
        sys.exit("::error::A video came out without its voice, so it was not kept. Press the button again.")


def waiting() -> list[str]:
    sys.path.insert(0, str(ROOT / "maker"))
    import hadith
    return [n for n in hadith.unfinished() if (ROOT / "hadith-voice" / "out" / f"{n}.mp3").exists()]


def checked(name: str) -> bool:
    sys.path.insert(0, str(ROOT / "maker"))
    import verify
    meta = json.loads((HERE / "meta" / f"{name}.json").read_text(encoding="utf-8"))
    bad, _ = verify.hadith_text(meta["caption"], verify.spoken_lines(name))
    if bad:
        print(f"::warning::{name} was not made: {'; '.join(bad)}", flush=True)
        set_aside(name)
        return False
    out = ROOT / "hadith" / "drafts" / f"hadith-{name}-h1.mp4"
    for _ in range(2):
        render(name)
        bad = verify.faults(out)
        if not bad:
            return True
        print(f"::warning::{name}: {'; '.join(bad)}", flush=True)
        out.unlink()
    set_aside(name)
    return False


def set_aside(name: str) -> None:
    path = ROOT / "hadith" / "on-hold.json"
    held = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    path.write_text(json.dumps(sorted({*held, name}), ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("name", nargs="?")
    ap.add_argument("--out")
    ap.add_argument("--batch", type=int)
    a = ap.parse_args()
    if a.batch:
        done = 0
        for name in waiting():
            if done == a.batch:
                break
            done += checked(name)
        print(f"rendered {done}")
        if not done and a.batch:
            sys.exit("::error::No Hadith video passed the checks")
    elif a.name:
        render(a.name, a.out)
    else:
        ap.error("give a name or --batch N")
    return 0


def render(name: str, target: str | None = None) -> None:
    meta = json.loads((HERE / "meta" / f"{name}.json").read_text(encoding="utf-8"))
    voice = ROOT / "hadith-voice" / "out" / f"{name}.mp3"
    lines = script_lines(json.loads(voice.with_suffix(".json").read_text(encoding="utf-8")))
    if len(lines) != len(meta["lines"]):
        sys.exit(f"meta has {len(meta['lines'])} lines, the voice script has {len(lines)}")
    cuts, delays = timeline(lines, PAUSE)
    total = round(duration(voice) + delays[-1] + TAIL, 2)
    out = Path(target) if target else ROOT / "hadith" / "drafts" / f"hadith-{name}-h1.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    own = [HERE / "pictures" / p for p in meta.get("pictures", [])]
    donor = ROOT / "hadith" / "videos" / meta["scene"]

    from playwright.sync_api import sync_playwright

    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
        tmp = Path(tmp)
        if own:
            spoken = [line[0][1] + delays[i] - 0.3 for i, line in enumerate(lines)]
            starts = [0.0] + [spoken[i] for i in meta["pictureLines"][1:]]
            donor = tmp / "scene.mp4"
            own_scene(own, starts, total, donor)
        dur = duration(donor)
        light = list(run(["ffmpeg", "-v", "error", "-i", str(donor), "-vf",
                          f"scale={W}:{H},fps=10,crop=8:80:2:410,format=gray,scale=1:1:flags=area", "-f", "rawvideo", "-pix_fmt", "gray", "-"]))
        try:
            browser = p.chromium.launch(channel="msedge", headless=True)
        except Exception:  # noqa: BLE001 - GitHub runners have Chromium, not Edge
            browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": W, "height": TOP})
        page.goto((HERE / "overlay.html").as_uri())
        page.evaluate("d => setup(d)", {
            "fade": FADE, "light": light, "every": total / dur / 10, "total": total, "lead": LEAD,
            "hook": meta["hook"], "hookAccent": meta.get("hookAccent", []), "short": meta["short"],
            "sourceAr": meta["sourceAr"], "sourceEn": meta["sourceEn"],
            "sourceAt": total - TAIL - 0.5, "scenes": scenes(meta, lines, delays, total)})
        page.evaluate("document.fonts.load('700 40px Amiri', 'ﷺ')")
        page.evaluate("document.fonts.ready")
        if not page.evaluate("fontsOk()"):
            sys.exit("Fonts did not load (network?)")
        page.evaluate("fit()")

        frames = int(total * FPS)
        last_key, shot = None, b""
        with open(tmp / "text.pngs", "wb") as fh:
            for f in range(frames):
                key = page.evaluate("t => seek(t)", f / FPS)
                if key != last_key:
                    shot, last_key = page.screenshot(type="png", omit_background=True), key
                fh.write(shot)
                if f % (FPS * 5) == 0:
                    print(f"{f * 100 // frames}%", flush=True)
        spaced_voice(voice, cuts, delays, total, tmp / "voice.wav")
        page.evaluate("skyMask()")
        (tmp / "mask.png").write_bytes(page.screenshot(type="png"))
        if own:
            (tmp / "mask.png").write_bytes((HERE / "clear.png").read_bytes())
        graph = (f"[0:v]setpts=PTS*{total / dur},fps={FPS},scale={W}:{H},format=yuv444p,split[bg][edge];"
                 f"[edge]crop=50:{TOP}:2:0,scale=5:{TOP}:flags=area,median=radius=2:radiusV=25,avgblur=sizeX=1:sizeY=6,crop=1:{TOP}:2:0,scale={W}:{TOP}:flags=neighbor[sky];"
                 f"[3:v]format=gray[mask];[sky][mask]alphamerge[cover];[bg][cover]overlay=0:0:format=yuv444[clean];"
                 f"[clean][1:v]overlay=0:0:format=yuv444,format=yuv420p[v]")
        subprocess.run(
            ["ffmpeg", "-v", "error", "-nostdin", "-y", "-i", str(donor), "-f", "image2pipe", "-framerate", str(FPS), "-c:v", "png",
             "-i", str(tmp / "text.pngs"), "-i", str(tmp / "voice.wav"), "-loop", "1", "-framerate", str(FPS), "-i", str(tmp / "mask.png"), "-filter_complex", graph, "-map", "[v]", "-map", "2:a",
             "-t", str(total), "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-c:a", "aac", "-b:a", "128k",
             "-movflags", "+faststart", str(tmp / "out.mp4")], check=True)
        browser.close()
        check_sound(tmp / "out.mp4", voice)
        out.write_bytes((tmp / "out.mp4").read_bytes())
    print(f"done: {out} ({total}s)")


if __name__ == "__main__":
    sys.exit(main())
