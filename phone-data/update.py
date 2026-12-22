"""Data the phone app cannot get by itself: pictures, follower numbers and which posts went out.

  python phone-data/update.py pictures|posts|all

Changes nothing in Buffer: the Quran queue is only listed, the Hadith check is a dry run.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
TZ = timezone(timedelta(hours=3))
THUMBS = HERE / "thumbs"
PROFILES = {
    "quran": {"tiktok": "qurano_97", "instagram": "qurano_97_"},
    "hadith": {"tiktok": "haditho_97", "instagram": "haditho_97"},
}
POSTED_LINE = re.compile(r"Posted( TikTok)?: (\S+\.mp4) .*?(https://\S+?)[\"',]*$")
LIST_QUEUE = """
import json, post
org = post.gql("query { account { organizations { id } } }")["account"]["organizations"][0]["id"]
out = {}
for svc, ch in post.find_channels().items():
    res = post.gql("query($i: PostsInput!) { posts(input: $i, first: 50) { edges { node { dueAt } } } }",
                   {"i": {"organizationId": org, "filter": {"channelIds": [ch["id"]], "status": ["scheduled"]}}})
    out[svc] = sorted(e["node"]["dueAt"] for e in res["posts"]["edges"] if e["node"]["dueAt"])
print("QUEUE " + json.dumps(out))
"""


def read(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else default


def write(path: Path, value) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")


def now() -> str:
    return datetime.now(TZ).isoformat(timespec="seconds")


def pictures() -> None:
    """One small picture for every video the app can show; the others go."""
    since = (datetime.now(TZ) - timedelta(days=1)).date().isoformat()
    wanted = {}
    for base in (ROOT, ROOT / "hadith"):
        for e in read(base / "schedule.json", {}).get("videos", []):
            if e["date"][:10] >= since:
                wanted[Path(e["file"]).stem] = None
    for d in read(ROOT / "quran" / "drafts.json", []):
        wanted[Path(d["file"]).stem] = None
    for p in (ROOT / "hadith" / "drafts").glob("*.mp4"):
        wanted[p.stem] = None
    THUMBS.mkdir(exist_ok=True)
    for old in THUMBS.glob("*.jpg"):
        if old.stem not in wanted:
            old.unlink()
    for stem in wanted:
        out = THUMBS / f"{stem}.jpg"
        if out.exists():
            continue
        for src in (ROOT / "quran" / "covers" / f"{stem}.jpg", ROOT / "hadith" / "drafts" / f"{stem}.mp4",
                    ROOT / "hadith" / "videos" / f"{stem}.mp4"):
            if src.exists():
                seek = ["-ss", "0.8"] if src.suffix == ".mp4" else []
                subprocess.run(["ffmpeg", "-v", "error", "-y", *seek, "-i", str(src), "-frames:v", "1",
                                "-vf", "scale=540:-2", "-q:v", "5", str(out)], check=True)
                break
        else:
            print(f"no picture source for {stem}")


def posts() -> bool:
    """What Buffer still holds (Quran) and the links of the posts that went out (Hadith)."""
    ok = True
    data = read(HERE / "posts.json", {"links": {}})
    env = {k: v for k, v in os.environ.items() if not k.startswith("BUFFER_API_KEY")}
    r = subprocess.run([sys.executable, "-c", LIST_QUEUE], cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                       env={**env, "BUFFER_API_KEY": os.environ.get("BUFFER_API_KEY", ""), "PYTHONPATH": str(ROOT)})
    m = re.search(r"^QUEUE (.+)$", r.stdout, re.M)
    if m:
        data["queued"] = json.loads(m[1])
    else:
        ok = False
        print("::error::The Quran post check failed: " + (r.stderr or r.stdout).strip()[-300:])

    health = ROOT / "hadith" / "health.json"
    before = health.read_bytes() if health.exists() else None
    r = subprocess.run([sys.executable, "hadith_health.py"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                       env={**env, "BUFFER_API_KEY": os.environ.get("BUFFER_API_KEY_HADITH", ""), "ACCOUNT": "hadith", "DRY_RUN": "1"})
    if before is not None:
        health.write_bytes(before)   # the daily check keeps its own result
    if "videos_left" in r.stdout:
        links = {"instagram": {}, "tiktok": {}}
        for line in r.stdout.splitlines():
            m = POSTED_LINE.search(line)
            if m:
                links["tiktok" if m[1] else "instagram"][m[2]] = m[3]
        data["links"] = links
    else:
        ok = False
        print("::error::The Hadith post check failed: " + (r.stderr or r.stdout).strip()[-300:])
    if ok:
        data["at"] = now()
    write(HERE / "posts.json", data)
    return ok


def number(text: str) -> int:
    s = text.replace(",", "").upper()
    return int(float(s.rstrip("KM")) * {"K": 1000, "M": 1_000_000}.get(s[-1:], 1))


def followers() -> None:
    """Public profile numbers. A platform may refuse GitHub's machines; then the last known number stays."""
    from playwright.sync_api import sync_playwright

    out: dict = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        page = browser.new_page(locale="en-US")
        for acc, plats in PROFILES.items():
            for plat, handle in plats.items():
                try:
                    if plat == "tiktok":
                        page.goto(f"https://www.tiktok.com/@{handle}", timeout=30000)
                        page.wait_for_timeout(3000)
                        s = page.evaluate("""() => JSON.parse(document.getElementById(
                            '__UNIVERSAL_DATA_FOR_REHYDRATION__').textContent)
                            .__DEFAULT_SCOPE__['webapp.user-detail'].userInfo.stats""")
                        got = {"followers": s["followerCount"], "likes": s["heartCount"], "posts": s["videoCount"]}
                    else:
                        page.goto(f"https://www.instagram.com/{handle}/", timeout=30000)
                        page.wait_for_timeout(4000)
                        meta = page.get_attribute('meta[name="description"]', "content", timeout=5000) or ""
                        m = re.search(r"([\d.,KM]+) Followers, [\d.,KM]+ Following, ([\d.,KM]+) Posts", meta)
                        got = {"followers": number(m[1]), "posts": number(m[2])}
                    out.setdefault(acc, {})[plat] = got
                    print(f"{plat} {handle}: {got['followers']} followers")
                except Exception as exc:  # noqa: BLE001 - one refused page must not lose the others
                    print(f"::warning::{plat} {handle} could not be read: {type(exc).__name__}")
        browser.close()
    if out:
        data = read(HERE / "stats.json", {"at": None, "days": {}})
        today = data["days"].setdefault(datetime.now(TZ).date().isoformat(), {})
        for acc, plats in out.items():
            today.setdefault(acc, {}).update(plats)
        data["days"] = dict(sorted(data["days"].items())[-120:])
        data["at"] = now()
        write(HERE / "stats.json", data)


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    pictures()
    fine = posts() if what in ("posts", "all") else True
    if what == "all":
        try:
            followers()
        except Exception as exc:  # noqa: BLE001 - numbers are nice to have, the post check is not lost for them
            print(f"::warning::Follower numbers could not be read: {type(exc).__name__}")
    sys.exit(0 if fine else 1)
