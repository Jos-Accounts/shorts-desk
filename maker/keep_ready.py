#!/usr/bin/env python3
"""THE OWNER'S STANDING RULE (2026-12-23): both accounts always have at least 5 videos ready to post.

  python maker/keep_ready.py          approve what has to be approved, print what to make

Checked every day by keep-ready.yml, for Quran and Hadith alike:
- 5 or fewer ready: a video that has waited 24 hours for the owner is approved without them.
- More than 5 ready: nothing is ever approved without the owner.
- Ready and waiting together 6 or fewer: one new video is started. It starts at 6, not below 5, because
  one is posted every day and the new one may wait 24 hours: started later, the stock would drop to 4.
- One new video a day. If the maker failed, it is tried once more the same day.
- When it fell behind (5 or fewer, ready and waiting together, after failures or refusals) it makes 2 a day until
  the stock is back: one a day would only replace the one that is posted.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TZ = timezone(timedelta(hours=3))   # Riyadh
KEEP, WAIT, TRIES = 5, timedelta(hours=24), 2
STATE = "keep-ready.json"           # when each waiting video was first seen, and what was started today


def read(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def write(path: Path, data, indent: int) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=indent) + "\n", encoding="utf-8", newline="\n")


def base(root: Path, account: str) -> Path:
    return root if account == "quran" else root / "hadith"


def ready(root: Path, account: str, now: datetime) -> int:
    """Days still to be posted; today counts until its post time."""
    b = base(root, account)
    hh, mm = map(int, read(b / "config.json", {}).get("post_time", "21:00").split(":"))
    today = now.date().isoformat()
    first = today if (now.hour, now.minute) < (hh, mm) else (now.date() + timedelta(days=1)).isoformat()
    return len({e["date"][:10] for e in read(b / "schedule.json", {"videos": []})["videos"] if e.get("kind") != "extra" and e["date"][:10] >= first})


def waiting(root: Path, account: str) -> dict[str, dict]:
    if account == "quran":
        dated = {e["file"] for e in read(root / "schedule.json", {"videos": []})["videos"]}
        return {d["file"]: d for d in read(root / "quran" / "drafts.json", []) if d["file"] not in dated}
    out = {}
    for p in sorted((root / "hadith" / "drafts").glob("*.mp4")):
        meta = read(root / "hadith-render" / "meta" / f"{p.stem[7:-3]}.json", None)
        if meta:
            out[p.name] = {"file": p.name, "size": p.stat().st_size, "caption": meta["caption"], "kind": "regular"}
    return out


def approve(root: Path, account: str, d: dict, now: datetime) -> str:
    """The same as the Approve button: the next free day."""
    path = base(root, account) / "schedule.json"
    sched = read(path, None)
    taken = {e["date"][:10] for e in sched["videos"] if e.get("kind") != "extra"}
    day = now.date() + timedelta(days=1)
    while day.isoformat() in taken:
        day += timedelta(days=1)
    entry = {"date": day.isoformat(), "file": d["file"], "size": d["size"], "caption": d["caption"], "kind": d.get("kind", "regular")}
    if account == "quran":
        entry["plan_id"] = d.get("plan_id")
        drafts = root / "quran" / "drafts.json"
        write(drafts, [x for x in read(drafts, []) if x["file"] != d["file"]], 1)
    else:
        (root / "hadith" / "drafts" / d["file"]).replace(root / "hadith" / "videos" / d["file"])
    sched["videos"] = sorted([*sched["videos"], entry], key=lambda e: e["date"])
    write(path, sched, 1 if account == "quran" else 2)
    return entry["date"]


def check(root: Path, now: datetime, busy: set[str]) -> tuple[list[str], dict[str, int]]:
    """Returns (what was done, how many new videos each account needs now)."""
    state, said, make = read(root / STATE, {}), [], {}
    for account in ("quran", "hadith"):
        mine = state.setdefault(account, {})
        drafts = waiting(root, account)
        today, before = now.date().isoformat(), mine.get("seen", {})
        seen = {f: before.get(f, now.isoformat(timespec="minutes")) for f in drafts}
        if set(seen) - set(before):
            mine["arrived"] = today      # today's new video is there
        have = ready(root, account, now)
        notes = read(root / "phone-data" / "checks.json", {})   # verify.py: what it found wrong waits for the owner
        for f in sorted(drafts, key=lambda f: seen[f]):
            if have > KEEP or now - datetime.fromisoformat(seen[f]) < WAIT:
                break
            if notes.get(f, {}).get("text") or notes.get(f, {}).get("video"):
                continue
            day = approve(root, account, drafts[f], now)
            seen.pop(f)
            have += 1
            said.append(f"{account}: approved {f} for {day}, nobody decided within 24 hours")
        mine["seen"] = seen
        tries = mine.get("tries", ["", 0])
        done = tries[1] if tries[0] == today else 0
        if have + len(seen) <= KEEP + 1 and account not in busy and done < TRIES and mine.get("arrived") != today:
            mine["tries"] = [today, done + 1]
            make[account] = 2 if have + len(seen) <= KEEP else 1
        said.append(f"{account}: {have} ready, {len(seen)} waiting" + (f", starting {make[account]} new" if account in make else ""))
    write(root / STATE, state, 1)
    return said, make


if __name__ == "__main__":
    done, wanted = check(ROOT, datetime.now(TZ), set(os.environ.get("BUSY", "").split()))
    print("\n".join(done))
    with open(os.environ.get("GITHUB_OUTPUT", os.devnull), "a", encoding="utf-8") as fh:
        fh.write("make=" + " ".join(f"{a}:{n}" for a, n in wanted.items()) + "\n")
