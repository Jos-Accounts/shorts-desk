#!/usr/bin/env python3
"""New Quran videos on GitHub, in the same style as the ones already posted.

  python quran-make/make.py ideas 5     choose 5 passages  -> quran-make/queue.json
  python quran-make/make.py footage     find background clips for them
  python quran-make/make.py render      recitation, text, video, checks
  python quran-make/make.py upload      videos to the release, details to quran/drafts.json

Passages: first the rows left in content/plan.csv, then new ones chosen from the whole
Quran. Verse text and translation always come from the Quran APIs, never from the model.
Recitation: Al-Minshawi, per-verse files with word timings from Quran.com.
Backgrounds: the approved night-weather clips plus one new free Mixkit clip per video,
taken only if it is dark, calm and shows no people.
"""
from __future__ import annotations

import base64
import csv
import datetime as dt
import html
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE / "src"), str(ROOT / "maker")]
import patient  # noqa: E402,F401 - downloads wait and try again
import requests  # noqa: E402

import common  # noqa: E402
import llm  # noqa: E402
import quran_com  # noqa: E402
import verify  # noqa: E402
from common import FPS, MAX_DURATION, READY, duration_of  # noqa: E402,F401

QUEUE = HERE / "queue.json"
FOOTAGE = common.ASSETS / "footage"
LIBRARY = FOOTAGE / "library.csv"
DRAFTS = ROOT / "quran" / "drafts.json"
COVERS = ROOT / "quran" / "covers"
RELEASE = "videos"
RECITER = "minshawi"
LONGEST = 52.0   # seconds of recitation that still fit in a 60-second video
SHORTEST = 9.0
THEMES = ["hope", "forgiveness", "patience", "mercy", "hereafter", "gratitude", "trust"]
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36"}
SKIP = re.compile(r"\b(kill|fight|fought|slay|battle|war|punish\w*|torment|Hell\w*|Fire|curse\w*|disbeliev\w*|polythe\w*|hypocrit\w*|"
                  r"wives|wife|women|divorc\w*|menstru\w*|inherit\w*|fornicat\w*|adulter\w*|swine|intoxicant\w*|slave\w*|Jews?|"
                  r"Christians?|Scripture|Pharaoh|Children of Israel|blood|cut off|destroy\w*|wrongdo\w*|wealth in usury|interest|"
                  r"captives?|booty|spoils|witness(?:es)? from|debt|Satan|devils?|graveyards?|reverted|astray|"
                  r"deny|denied|deniers|liars?|mock\w*|enem\w*|doom\w*|perish\w*|criminals?|evildoers?)\b", re.I)
TOUCH = re.compile(r"merciful|mercy|forgiv|guid(?:e|ance)|patien|trust|rel(?:y|ied) upon|grateful|gratitude|Paradise|gardens?|heavens and the earth|"
                   r"peace|light|remember|remembrance|hope|near|suppl|sufficient|ease|relief|provi|bless|love|prais|exalted|repent|good deed|"
                   r"righteous|with (?:you|us|them)|never forsake|reward", re.I)
MOODS = {  # footage search words on Mixkit, all in the look of the current videos
    "rain": ["rain", "storm-clouds"], "night": ["night-sky", "night"], "moon": ["moon"], "fog": ["fog", "mist"],
    "clouds": ["clouds", "dark-clouds"], "stars": ["stars"], "sea": ["ocean", "sea"], "dusk": ["sunset", "dusk"],
    "mountains": ["mountain"], "trees": ["forest", "tree"], "desert": ["desert"],
}
PEOPLE = re.compile(r"\b(man|men|woman|women|girls?|boys?|people|person|couple|family|friends?|child\w*|kids?|bab(?:y|ies)|portrait|face|hands?|"
                    r"silhouette|runner|surfer|driver|hiker|walking|dancing|party|bar|beer|wine|church|cross|temple|buddh\w*|statue|"
                    r"halloween|witch|zombie|dog|cat|horse|bikini|swim\w*|concert|christmas|flag|animation|loop|logo|time.?lapse|lightning|"
                    r"fireworks|drone|plane|car|cars|traffic|astronaut|alien)\b", re.I)


# ---------------------------------------------------------------- helpers
def read_json(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def ref_of(e: dict) -> str:
    a, b = int(e["ayah_start"]), int(e["ayah_end"] or e["ayah_start"])
    return f"{int(e['surah'])}-{a}" + (f"-{b}" if b != a else "")


def used_verses() -> set[tuple[int, int]]:
    """Every verse in a video that is scheduled, posted, waiting for approval or refused."""
    files = [e["file"] for e in read_json(ROOT / "schedule.json", {"videos": []})["videos"]]
    files += [e["file"] for e in read_json(DRAFTS, [])]
    files += read_json(ROOT / "quran" / "rejected.json", [])   # refused by the owner
    files += [r.get("file", "") for r in read_json(ROOT / "posted.json", {}).values()]
    out = set()
    for f in files:
        m = re.search(r"_(\d+)-(\d+)(?:-(\d+))?\.mp4$", f)
        if m:
            out |= {(int(m[1]), a) for a in range(int(m[2]), int(m[3] or m[2]) + 1)}
    return out


def refused(reason: str) -> list[dict]:
    """What the owner refused for this reason on the phone page (refusals.json), newest last."""
    return [r for r in read_json(ROOT / "refusals.json", []) if r["account"] == "quran" and r["reason"] == reason]


def verses(e: dict) -> set[tuple[int, int]]:
    return {(int(e["surah"]), a) for a in range(int(e["ayah_start"]), int(e["ayah_end"] or e["ayah_start"]) + 1)}


def recitation_seconds(e: dict) -> float:
    return sum(duration_of(quran_com.fetch_audio(RECITER, s, a)) for s, a in sorted(verses(e)))


# ---------------------------------------------------------------- 1. passages
def whole_quran() -> list[dict]:
    for n in range(4):
        r = requests.get("https://api.alquran.cloud/v1/quran/en.sahih", headers=UA, timeout=90)
        if r.ok:
            return r.json()["data"]["surahs"]
        time.sleep(3 * (n + 1))
    raise SystemExit("Could not read the Quran translation")


def windows(surahs: list[dict], used: set) -> list[dict]:
    """Random runs of one to four verses that read as complete sentences."""
    out = []
    for _ in range(4000):
        s = random.choice(surahs)
        ayat = s["ayahs"]
        start = random.randrange(len(ayat))
        n = random.choice([1, 1, 2, 2, 3, 3, 4, 5])
        run = ayat[start:start + n]
        text = " ".join(a["text"] for a in run)
        words = len(text.split())
        entry = {"surah": s["number"], "ayah_start": run[0]["numberInSurah"], "ayah_end": run[-1]["numberInSurah"]}
        if len(run) < n or not 18 <= words <= 105 or SKIP.search(text) or not TOUCH.search(text) \
                or text.count('"') % 2 or verses(entry) & used:
            continue
        if not re.match(r"^[\"“\[(]*[A-Z]", text) or re.match(r"^\W*(And|But|So|Then|Or|Nor|That|Who|Which|Those who|Except|Until|When|He said|They|For you)\b", text) \
                or not re.search(r"[.!?][\"”')\]]*\s*$", text):
            continue
        out.append({**entry, "text": text, "name": s["englishName"]})
        if len(out) >= 60:
            break
    return out


def new_passages(count: int, used: set) -> list[dict]:
    surahs = whole_quran()
    options, out, unwanted = windows(surahs, used), [], []
    for r in refused("words")[-5:]:
        m = re.search(r"_(\d+)-(\d+)(?:-(\d+))?\.mp4$", r["file"])
        if m:
            unwanted.append(" ".join(a["text"] for a in surahs[int(m[1]) - 1]["ayahs"][int(m[2]) - 1:int(m[3] or m[2])])[:400])
    avoid = "\n\nThe owner refused these passages. Do not choose one with the same subject:\n- " + "\n- ".join(unwanted) if unwanted else ""
    while options and len(out) < count:
        batch, options = options[:7], options[7:]
        listing = "\n".join(f"{i}. {b['name']} {b['surah']}:{b['ayah_start']}-{b['ayah_end']}: {b['text']}" for i, b in enumerate(batch))
        ans = llm.ask(
            "You pick one Quran passage for a calm recitation video for a general Muslim audience. Choose the passage that touches the "
            "heart most and is fully clear on its own: a supplication, Allah's mercy or nearness, hope, patience, gratitude, trust, "
            "signs in creation, or Paradise. Do not choose legal rulings, warnings, stories that need context, or a text that starts or "
            f"ends in the middle of a thought.{avoid}\n\n{listing}\n\nGive the number of the best one, or -1 if none fits, and its theme.",
            llm.obj(best={"type": "integer", "minimum": -1, "maximum": len(batch) - 1}, theme=llm.one_of(*THEMES)), temperature=0.2)
        if ans["best"] < 0:
            continue
        b = batch[ans["best"]]
        e = {"id": f"n{b['surah']}-{b['ayah_start']}-{b['ayah_end']}", "surah": str(b["surah"]), "ayah_start": str(b["ayah_start"]),
             "ayah_end": str(b["ayah_end"]), "reciter": RECITER, "theme": ans["theme"], "kind": "regular"}
        if verses(e) & used:
            continue
        seconds = recitation_seconds(e)
        if not SHORTEST <= seconds <= LONGEST:
            print(f"  {b['surah']}:{b['ayah_start']}-{b['ayah_end']} recitation is {seconds:.0f} s, not used", flush=True)
            continue
        used |= verses(e)
        out.append(e)
        print(f"new: {b['name']} {b['surah']}:{b['ayah_start']}-{b['ayah_end']} · {ans['theme']} · {seconds:.0f} s", flush=True)
    return out


def plan_rows(count: int, used: set) -> list[dict]:
    out = []
    with common.PLAN_CSV.open(encoding="utf-8") as f:
        for e in csv.DictReader(f):
            if len(out) == count:
                break
            if verses(e) & used:
                continue
            seconds = recitation_seconds(e)
            if seconds <= LONGEST:
                used |= verses(e)
                out.append(dict(e))
                print(f"plan: {ref_of(e)} · {e['theme']} · {seconds:.0f} s", flush=True)
    return out


def ideas(count: int, fresh: bool) -> None:
    used = used_verses()
    chosen = [] if fresh else plan_rows(count, used)
    if len(chosen) < count:
        chosen += new_passages(count - len(chosen), used)
    if not chosen:
        raise SystemExit("::error::No passage passed the checks this time. Try again.")
    write_json(QUEUE, chosen)


# ---------------------------------------------------------------- 2. footage
CARD = re.compile(r'data-algolia-analytics-object-id="video-(\d+)".*?overlay-video-title">\s*(.*?)\s*</span>', re.S)


def web(url: str, **kw) -> requests.Response:
    for n in range(4):
        try:
            r = requests.get(url, headers=UA, timeout=120, **kw)
            if r.status_code in (200, 404, 403):
                return r
        except requests.RequestException:
            pass
        time.sleep(2 * (n + 1))
    raise RuntimeError(f"no answer from {url}")


def library() -> list[dict]:
    with LIBRARY.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def clip_path(clip_id: str) -> Path:
    return FOOTAGE / (f"mixkit_{clip_id}.mp4" if clip_id.isdigit() else f"{clip_id}.mp4")


def download(row: dict) -> bool:
    """A library clip by its id: Pexels and Mixkit give the file without an account."""
    out = clip_path(row["id"])
    if out.exists():
        return True
    if row["id"].isdigit():
        urls = [f"https://assets.mixkit.co/videos/{row['id']}/{row['id']}-1080.mp4"]
    else:
        urls = [f"https://www.pexels.com/download/video/{row['id'].split('_')[1]}/"]
    for url in urls:
        r = web(url)
        if r.status_code == 200 and len(r.content) > 500_000:
            out.write_bytes(r.content)
            try:
                duration_of(out)
                return True
            except (subprocess.CalledProcessError, KeyError, ValueError):
                out.unlink()
    print(f"  clip {row['id']} could not be downloaded", flush=True)
    return False


def measure(clip: str) -> tuple[float, float]:
    """(average brightness 0-255, restlessness) of the first seconds, like library.csv `motion`."""
    p = subprocess.run([common.ffmpeg_bin(), "-v", "error", "-ss", "1", "-i", clip, "-t", "6", "-vf",
                        "scale=320:-2,fps=10,signalstats,metadata=print:file=-", "-f", "null", "-"],
                       capture_output=True, text=True, timeout=180)
    lum = [float(x) for x in re.findall(r"signalstats\.YAVG=([0-9.]+)", p.stdout)]
    mov = [float(x) for x in re.findall(r"signalstats\.YDIF=([0-9.]+)", p.stdout)]
    return (sum(lum) / len(lum), sum(mov) / len(mov)) if lum and mov else (255.0, 99.0)


def looks_right(clip: str) -> bool:
    """Show three frames to the model and ask what is in them."""
    p = subprocess.run([common.ffmpeg_bin(), "-v", "error", "-i", clip, "-vf", "fps=1/3,scale=448:-2,tile=1x3", "-frames:v", "1",
                        "-f", "image2pipe", "-c:v", "mjpeg", "-"], capture_output=True, timeout=180)
    if len(p.stdout) < 2000:
        return False
    a = llm.ask("These are three frames of one video. It would be the quiet background of a Quran recitation. Look carefully and answer: "
                "does it show any person or body part? any animal? any writing, logo, cross, statue or alcohol? "
                "is it a real filmed scene of nature, sky, weather or an empty place, with a calm mood?",
                llm.obj(what=llm.TEXT, person=llm.BOOL, animal=llm.BOOL, writing_or_symbol=llm.BOOL, calm_real_scene=llm.BOOL),
                temperature=0.0, images=[base64.b64encode(p.stdout).decode()])
    ok = a["calm_real_scene"] and not (a["person"] or a["animal"] or a["writing_or_symbol"])
    print(f"    {'yes' if ok else 'no '} · {a['what'][:90]}", flush=True)
    return ok


def verse_text(e: dict) -> str:
    from fetch_text import fetch_ayah
    return " ".join(fetch_ayah(s, a)["english"] for s, a in sorted(verses(e)))


def free_to_use(clip_id: str) -> bool:
    """Mixkit mixes free clips with restricted ones in the same lists; only the clip's own page says which."""
    page = web(f"https://mixkit.co/free-stock-video/x-{clip_id}/")
    return page.status_code == 200 and "Stock Video Free License" in page.text and "Restricted License" not in page.text


def search_clip(e: dict, known: set[str]) -> dict | None:
    """One new background clip whose subject suits the verses."""
    ans = llm.ask(f"Quran passage: {verse_text(e)}\n\nWhich two background moods fit these verses best for a calm, dark, cinematic video?",
                  llm.obj(first=llm.one_of(*MOODS), second=llm.one_of(*MOODS)), temperature=0.3)
    tried = 0
    for mood in dict.fromkeys([ans["first"], ans["second"], "night", "clouds"]):
        for tag in MOODS[mood]:
            page = web(f"https://mixkit.co/free-stock-video/{tag}/")
            found = [(i, html.unescape(t)) for i, t in CARD.findall(page.text)] if page.status_code == 200 else []
            random.shuffle(found)
            for clip_id, title in found:
                if clip_id in known or PEOPLE.search(title):
                    continue
                known.add(clip_id)
                full = f"https://assets.mixkit.co/videos/{clip_id}/{clip_id}-1080.mp4"
                small = f"https://assets.mixkit.co/videos/{clip_id}/{clip_id}-360.mp4"
                if requests.head(full, headers=UA, timeout=30).status_code != 200:
                    continue
                try:
                    light, motion = measure(small)
                    if light > 80 or motion > 2.6 or common.duration_of(small) < 8:
                        continue
                    print(f"  checking {title}", flush=True)
                    if looks_right(small) and free_to_use(clip_id):
                        return {"id": clip_id, "mood": "arabian_night", "title": title, "source": f"https://mixkit.co (video {clip_id})",
                                "license": "Mixkit Stock Video Free License", "motion": f"{motion:.2f}"}
                except (subprocess.SubprocessError, RuntimeError, KeyError, ValueError):
                    pass
                tried += 1
                if tried >= 6:
                    return None
    return None


def footage() -> None:
    queue, rows = read_json(QUEUE, []), library()
    known = {r["id"] for r in rows}
    recent = [c for d in read_json(DRAFTS, [])[-4:] for c in d.get("clips", [])]
    disliked = {c for r in refused("picture") for c in r.get("clips", [])}   # only when nothing else can be downloaded
    for e in queue:
        clips = []
        new = search_clip(e, known)
        if new and download(new):
            rows.append(new)
            clips.append(new["id"])
            print(f"found: {new['title']} for {ref_of(e)}", flush=True)
        order = random.sample(rows, len(rows))
        order.sort(key=lambda r: (r["id"] in disliked, recent.count(r["id"])))   # clips not seen lately come first
        for r in order:
            if len(clips) == 3:
                break
            if r["id"] not in clips and download(r):
                clips.append(r["id"])
        if not clips:
            raise SystemExit("::error::No background clip could be downloaded")
        recent += clips
        e["clips"] = clips
    with LIBRARY.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    write_json(QUEUE, queue)


# ---------------------------------------------------------------- 3. render and check
def render() -> None:
    queue = read_json(QUEUE, [])
    today, good = dt.date.today().isoformat(), 0
    for n, e in enumerate(queue, 1):
        out = READY / f"{today}_{ref_of(e)}"
        print(f"rendering {n} of {len(queue)}: {ref_of(e)}", flush=True)
        os.environ["QS_SCENES"] = ",".join(e["clips"])
        try:
            import check
            import cinematic
            cinematic.make(e, out, today)
            problems = check.check_video(out)
            text, _ = verify.quran_text(f"{out.name}.mp4", (out / "caption.txt").read_text(encoding="utf-8"))
            problems += text + verify.faults(out / "video.mp4")
        except (Exception, SystemExit) as exc:  # noqa: BLE001 - one bad passage must not stop the others
            problems = [str(exc)[-300:]]
        if problems:
            print(f"::warning::{ref_of(e)} was dropped: {'; '.join(problems)}", flush=True)
            shutil.rmtree(out, ignore_errors=True)
        else:
            good += 1
    if not good:
        raise SystemExit("::error::No video passed the checks")
    print(f"videos ready: {good} of {len(queue)}", flush=True)


# ---------------------------------------------------------------- 4. upload
def upload() -> None:
    drafts, queue = read_json(DRAFTS, []), {ref_of(e): e for e in read_json(QUEUE, [])}
    for d in sorted(READY.glob("*")):
        name = f"{d.name}.mp4"
        if any(x["file"] == name for x in drafts):
            continue
        src = json.loads((d / "source.json").read_text(encoding="utf-8"))
        tmp = d / name
        shutil.copyfile(d / "video.mp4", tmp)
        subprocess.run(["gh", "release", "upload", RELEASE, str(tmp), "--clobber"], check=True)
        COVERS.mkdir(parents=True, exist_ok=True)
        subprocess.run([common.ffmpeg_bin(), "-v", "error", "-y", "-i", str(d / "cover.jpg"), "-vf", "scale=640:-2", "-q:v", "4",
                        str(COVERS / f"{d.name}.jpg")], check=True)
        e = queue[d.name.split("_", 1)[1]]
        t = src["texts"]
        drafts.append({"file": name, "size": tmp.stat().st_size, "caption": (d / "caption.txt").read_text(encoding="utf-8").strip(),
                       "kind": e["kind"], "plan_id": e["id"], "theme": e["theme"], "seconds": src["duration"], "clips": e["clips"],
                       "surah": t[0]["api_raw"]["english"]["data"]["surah"]["englishName"], "made": dt.date.today().isoformat()})
        write_json(DRAFTS, drafts)
        print(f"uploaded {name}", flush=True)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "ideas":
        ideas(int(sys.argv[2]), fresh="--new" in sys.argv)
    elif cmd in ("footage", "render", "upload"):
        {"footage": footage, "render": render, "upload": upload}[cmd]()
    else:
        sys.exit(__doc__)
