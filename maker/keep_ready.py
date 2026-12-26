#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TZ = timezone(timedelta(hours=3))
KEEP, WAIT, TRIES = 5, timedelta(hours=24), 2
STATE = "keep-ready.json"


def read(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def write(path: Path, data, indent: int) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=indent) + "\n", encoding="utf-8", newline="\n")


def base(root: Path, account: str) -> Path:
    return root if account == "quran" else root / "hadith"


def ready(root: Path, account: str, now: datetime) -> int:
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
    state, said, make = read(root / STATE, {}), [], {}
    for account in ("quran", "hadith"):
        mine = state.setdefault(account, {})
        drafts = waiting(root, account)
        today, before = now.date().isoformat(), mine.get("seen", {})
        seen = {f: before.get(f, now.isoformat(timespec="minutes")) for f in drafts}
        if set(seen) - set(before):
            mine["arrived"] = today
        have = ready(root, account, now)
        notes = read(root / "phone-data" / "checks.json", {})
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
