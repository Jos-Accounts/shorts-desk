#!/usr/bin/env python3
"""A story from Surah Al-Kahf on the Quran Instagram every Friday morning.

  python quran-make/story.py render    make the story videos once (upright, same style as the videos)
  python quran-make/story.py queue     hand this Friday's story to Buffer

The videos take turns, one a week, so nothing has to be made again. quran/stories.json holds them, what went
out, and "approved": nothing is posted until the owner has seen the videos and it says true.
TikTok has no stories in Buffer, so this is Instagram only.
"""
from __future__ import annotations

import json
import os
import random
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STORIES = ROOT / "quran" / "stories"
STATE = ROOT / "quran" / "stories.json"
TZ = timezone(timedelta(hours=3))   # Riyadh
FRIDAY = 4
PASSAGES = [(1, 3), (13, 14), (28, 28), (45, 46), (107, 109), (110, 110)]


def load() -> dict:
    return json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {"approved": False, "time": "09:00", "videos": [], "posted": {}}


def save(state: dict) -> None:
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")


def render() -> None:
    sys.path[:0] = [str(HERE), str(HERE / "src"), str(ROOT / "maker")]
    import check
    import cinematic
    import common
    import make
    state, bad = load(), []
    STORIES.mkdir(parents=True, exist_ok=True)
    pool = make.library()
    random.shuffle(pool)
    for a, b in PASSAGES:
        ref = f"18-{a}" + (f"-{b}" if b != a else "")
        name = f"kahf_{ref}.mp4"
        if (STORIES / name).exists():
            continue
        clips = []
        while pool and len(clips) < 3:
            row = pool.pop()
            if make.download(row):
                clips.append(row["id"])
        if not clips:
            raise SystemExit("::error::No background clip could be downloaded")
        os.environ["QS_SCENES"] = ",".join(clips)
        entry = {"id": f"story{ref}", "surah": "18", "ayah_start": str(a), "ayah_end": str(b), "reciter": make.RECITER,
                 "theme": "jumuah", "kind": "jumuah"}
        out = common.READY / f"story_{ref}"
        print(f"rendering {ref}", flush=True)
        cinematic.make(entry, out, "story", aspect="9x16")
        problems = check.check_video(out)
        if problems:
            bad.append(f"{ref}: {'; '.join(problems)}")
            continue
        subprocess.run([common.ffmpeg_bin(), "-v", "error", "-y", "-i", str(out / "video.mp4"), "-c:v", "libx264", "-preset", "slow", "-crf", "23",
                        "-maxrate", "3500k", "-bufsize", "7000k", "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart",
                        str(STORIES / name)], check=True)
        shutil.copy(out / "qa_sheet.jpg", STORIES / f"{ref}.jpg") if (out / "qa_sheet.jpg").exists() else None
        state["videos"] = [v for v in state["videos"] if v["file"] != name] + [{"file": name, "size": (STORIES / name).stat().st_size}]
        save(state)
    if bad:
        raise SystemExit("::error::Not good enough to use: " + " | ".join(bad))


def next_friday(now: datetime, clock: str) -> datetime:
    hh, mm = map(int, clock.split(":"))
    due = (now + timedelta(days=(FRIDAY - now.weekday()) % 7)).replace(hour=hh, minute=mm, second=0, microsecond=0)
    return due if due > now + timedelta(minutes=10) else due + timedelta(days=7)


def queue(now: datetime) -> None:
    sys.path.insert(0, str(ROOT))
    import post
    state = load()
    if not state["approved"] or not state["videos"]:
        print("The stories are waiting for the owner's approval. Nothing was sent.")
        return
    due = next_friday(now, state["time"])
    day = due.date().isoformat()
    if day in state["posted"] or due - now > timedelta(days=2):
        print(f"Nothing to do now: the story of {day} " + ("is already in Buffer" if day in state["posted"] else "is more than two days away"))
        return
    v = state["videos"][len(state["posted"]) % len(state["videos"])]
    url = os.environ["STORY_BASE_URL"].rstrip("/") + "/" + v["file"]
    if not post.url_ready(url, v["size"]):
        raise SystemExit(f"::error::{url} is not reachable")
    channel = post.find_channels().get("instagram")
    if not channel:
        raise SystemExit("::error::No Instagram channel is connected in Buffer")
    res = post.gql(post.CREATE_POST, {"input": {
        "channelId": channel["id"], "text": "سورة الكهف", "schedulingType": "automatic", "mode": "customScheduled",
        "dueAt": due.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"), "needsApproval": False,
        "assets": [{"video": {"url": url}}], "metadata": {"instagram": {"type": "story", "shouldShareToFeed": False}}}})["createPost"]
    if res.get("__typename") != "PostActionSuccess":
        raise SystemExit(f"::error::Buffer did not take the story: {res.get('message') or res}")
    state["posted"][day] = {"file": v["file"], "instagram": {"buffer_post_id": res["post"]["id"], "due": due.isoformat()}}
    save(state)
    print(f"{v['file']} will be posted as a story on {day} at {state['time']}")


if __name__ == "__main__":
    if sys.argv[1:] == ["render"]:
        render()
    elif sys.argv[1:] == ["queue"]:
        queue(datetime.now(TZ))
    else:
        sys.exit(__doc__)
