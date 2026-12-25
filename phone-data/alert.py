#!/usr/bin/env python3
"""A Telegram message at once when a post did not go out. Silent when all is well.

  python phone-data/alert.py wait            sleep until 10 minutes after the next post time, if one is near
  python phone-data/alert.py check quran     ask Buffer about the posts of the last day (BUFFER_API_KEY)
  python phone-data/alert.py check quran --show    print instead of sending, remember nothing

GitHub often starts scheduled jobs late, so alert.yml starts early and waits here for the right moment.
Each missing post is reported once; alerts.json remembers which.
"""
from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TZ = timezone(timedelta(hours=3))   # Riyadh
STATE = ROOT / "alerts.json"
FIRST, SURE = timedelta(minutes=10), timedelta(minutes=25)   # Buffer needs some minutes; after 25 a waiting post is stuck
NAMES = {"quran": "القرآن", "hadith": "الحديث"}
PLATFORMS = {"instagram": "إنستغرام", "tiktok": "تيك توك", "youtube": "يوتيوب", "facebook": "فيسبوك"}


def read(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def base(account: str) -> Path:
    return ROOT if account == "quran" else ROOT / "hadith"


def at(day: datetime, clock: str) -> datetime:
    hh, mm = map(int, clock.split(":"))
    return day.replace(hour=hh, minute=mm, second=0, microsecond=0)


def post_times(now: datetime) -> list[datetime]:
    out = [at(now, read(base(a) / "config.json", {})["post_time"]) for a in NAMES]
    story = read(ROOT / "quran" / "stories.json", {})
    if story.get("approved") and now.weekday() == 3:
        out.append(at(now, story["time"]))
    return sorted(out)


def wait(now: datetime) -> float:
    """Seconds until the next post can be checked; 0 when none is that near."""
    for due in post_times(now):
        if timedelta(0) < due + FIRST - now < timedelta(minutes=75):
            return (due + FIRST - now).total_seconds()
    return 0


def due_posts(account: str, now: datetime) -> list[dict]:
    """Everything handed to Buffer whose time was in the last 24 hours."""
    records = [("فيديو", r) for r in read(base(account) / "posted.json", {}).values()]
    if account == "quran":
        records += [("ستوري", r) for r in read(ROOT / "quran" / "stories.json", {}).get("posted", {}).values()]
        records += [("ستوري", r) for r in read(ROOT / "quran" / "occasions.json", {}).get("posted", {}).values()]
    out = []
    for kind, rec in records:
        for p in PLATFORMS:
            r = rec.get(p)
            if isinstance(r, dict) and r.get("due") and r.get("buffer_post_id"):
                due = datetime.fromisoformat(r["due"])
                if now - timedelta(hours=24) < due <= now - FIRST:
                    out.append({"id": r["buffer_post_id"], "platform": p, "due": due, "kind": kind, "file": rec["file"]})
    return out


def verdict(item: dict, found: dict | None, now: datetime) -> str | None:
    """Why this post is missing, or None when it went out or it is too early to say."""
    status = (found or {}).get("status")
    if status == "sent":
        return None
    if status == "error":
        why = found.get("error") or found.get("errorMessage") or ""
        why = why if isinstance(why, str) else " ".join(str(v) for v in why.values() if v)
        return f"Buffer ما قدر ينشره. {why[:200]}".strip()
    if now - item["due"] < SURE:
        return None
    return "عالق في Buffer وما نزل" if status else "مو موجود في Buffer"


def never_sent(account: str, now: datetime) -> list[tuple[str, str]]:
    """Today's post time passed and nothing was handed to Buffer for it. Returns (key, words)."""
    out, today = [], now.date().isoformat()
    def has(records):
        return any(isinstance(r, dict) and r.get("due", "") and datetime.fromisoformat(r["due"]).astimezone(TZ).date() == now.date()
                   for rec in records for r in rec.values())
    if now > at(now, read(base(account) / "config.json", {})["post_time"]) + SURE and not has(read(base(account) / "posted.json", {}).values()):
        out.append((f"{account}-{today}", f"{NAMES[account]}: ما انرسل أي فيديو اليوم"))
    story = read(ROOT / "quran" / "stories.json", {})
    if account == "quran" and story.get("approved") and now.weekday() == 3 and now > at(now, story["time"]) + SURE and today not in story["posted"]:
        out.append((f"story-{today}", "القرآن: ستوري ليلة الجمعة ما انرسل اليوم"))
    if account == "quran" and (ROOT / "quran" / "occasions.json").exists():
        sys.path.insert(0, str(ROOT / "quran-make"))
        import occasions
        state = read(ROOT / "quran" / "occasions.json", {})
        for p in occasions.plan(state) if state["approved"] else []:
            if p["due"].date() == now.date() and now > p["due"] + SURE and p["key"] not in state["posted"]:
                why = "" if p["ready"] else " لأن بداية الشهر ما تأكدت، اضغط بداية الشهر في صفحة Shorts Desk"
                out.append((p["key"], f"القرآن: صورة المناسبة «{p['text']}» ما انرسلت اليوم{why}"))
    return out


def ask_buffer(account: str, platforms: set[str]) -> dict[str, dict]:
    os.environ["ACCOUNT"] = "" if account == "quran" else account
    sys.path.insert(0, str(ROOT))
    import hadith_health
    found = {}
    for p in platforms:
        found.update({x["id"]: x for x in hadith_health.buffer_posts(p)[1]})
    if hadith_health.problems:   # half an answer would raise false alarms
        raise SystemExit("::error::" + "; ".join(hadith_health.problems))
    return found


def check(account: str, now: datetime, buffer=ask_buffer) -> list[tuple[str, str]]:
    out, items = never_sent(account, now), due_posts(account, now)
    found = buffer(account, {i["platform"] for i in items}) if items else {}
    for i in items:
        why = verdict(i, found.get(i["id"]), now)
        if why:
            out.append((i["id"], f"{NAMES[account]}، {PLATFORMS[i['platform']]}: {i['kind']} {i['due'].astimezone(TZ):%H:%M} ما نزل\n{why}"))
    return out


if __name__ == "__main__":
    moment = datetime.now(TZ)
    if sys.argv[1:] == ["wait"]:
        seconds = wait(moment)
        print(f"waiting {seconds / 60:.0f} minutes", flush=True)
        time.sleep(seconds)
    elif sys.argv[1:2] == ["check"] and sys.argv[2] in NAMES:
        told = read(STATE, {})
        news = [(k, w) for k, w in check(sys.argv[2], moment) if k not in told]
        print("\n\n".join(w for _, w in news) or f"{sys.argv[2]}: nothing is missing")
        if news and "--show" not in sys.argv:
            from nightly import send
            send("\n\n".join(["🚨 *فيديو ما نزل*", *(w for _, w in news), "https://jos-accounts.github.io/shorts-desk/"]))
            old = (moment - timedelta(days=14)).isoformat()
            told = {k: v for k, v in told.items() if v > old} | {k: moment.isoformat(timespec="minutes") for k, _ in news}
            STATE.write_text(json.dumps(told, indent=1) + "\n", encoding="utf-8", newline="\n")
    else:
        sys.exit(__doc__)
