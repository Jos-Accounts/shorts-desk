#!/usr/bin/env python3
"""A picture story on the Quran Instagram every Thursday evening (the night of Friday): Surah Al-Kahf and the Friday prayer.

  python quran-make/story.py queue     hand this week's story to Buffer

The pictures in quran/stories take turns, one a week. quran/stories.json holds them, what went out, and
"approved": nothing is posted until the owner has seen the pictures and it says true.
TikTok has no stories in Buffer, so this is Instagram only.
Backgrounds: Redmond Caves (public domain, Wikimedia Commons), Mixkit 4312 and 4148 (free licence).
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATE = ROOT / "quran" / "stories.json"
TZ = timezone(timedelta(hours=3))   # Riyadh
THURSDAY = 3


def load() -> dict:
    return json.loads(STATE.read_text(encoding="utf-8"))


def save(state: dict) -> None:
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")


def next_story(now: datetime, clock: str) -> datetime:
    hh, mm = map(int, clock.split(":"))
    due = (now + timedelta(days=(THURSDAY - now.weekday()) % 7)).replace(hour=hh, minute=mm, second=0, microsecond=0)
    return due if due > now + timedelta(minutes=10) else due + timedelta(days=7)


def queue(now: datetime) -> None:
    sys.path.insert(0, str(ROOT))
    import post
    state = load()
    if not state["approved"] or not state["pictures"]:
        print("The stories are waiting for the owner's approval. Nothing was sent.")
        return
    due = next_story(now, state["time"])
    day = due.date().isoformat()
    if day in state["posted"] or due - now > timedelta(days=2):
        print(f"Nothing to do now: the story of {day} " + ("is already in Buffer" if day in state["posted"] else "is more than two days away"))
        return
    v = state["pictures"][len(state["posted"]) % len(state["pictures"])]
    url = os.environ["STORY_BASE_URL"].rstrip("/") + "/" + v["file"]
    if not post.url_ready(url, v["size"]):
        raise SystemExit(f"::error::{url} is not reachable")
    channel = post.find_channels().get("instagram")
    if not channel:
        raise SystemExit("::error::No Instagram channel is connected in Buffer")
    res = post.gql(post.CREATE_POST, {"input": {
        "channelId": channel["id"], "text": "ليلة الجمعة، سورة الكهف", "schedulingType": "automatic", "mode": "customScheduled",
        "dueAt": due.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"), "needsApproval": False,
        "assets": [{"image": {"url": url}}], "metadata": {"instagram": {"type": "story", "shouldShareToFeed": False}}}})["createPost"]
    if res.get("__typename") != "PostActionSuccess":
        raise SystemExit(f"::error::Buffer did not take the story: {res.get('message') or res}")
    state["posted"][day] = {"file": v["file"], "instagram": {"buffer_post_id": res["post"]["id"], "due": due.isoformat()}}
    save(state)
    print(f"{v['file']} will be posted as a story on {day} at {state['time']}")


if __name__ == "__main__":
    if sys.argv[1:] == ["queue"]:
        queue(datetime.now(TZ))
    else:
        sys.exit(__doc__)
