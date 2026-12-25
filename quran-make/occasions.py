#!/usr/bin/env python3
"""Picture stories on the Quran Instagram for the religious occasions of the year.

  python quran-make/occasions.py run      ask the owner about month starts, read the answers, hand due pictures to Buffer
  python quran-make/occasions.py check    are all pictures, Buffer and Telegram reachable? sends nothing
  python quran-make/occasions.py plan     the coming pictures with their dates

quran/occasions.json holds the pictures, what went out, and the month starts by the Umm al-Qura calendar.
The real start depends on the moon sighting. For Ramadan, Shawwal, Dhu al-Hijjah and Muharram the owner gets a Telegram
message with buttons; the answer moves the dates. Pictures marked "sure" are never posted before that answer, the
others are still right when the month starts a day earlier or later.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATE = ROOT / "quran" / "occasions.json"
TZ = timezone(timedelta(hours=3))   # Riyadh
AHEAD, DAY = timedelta(hours=20), timedelta(days=1)
NAMES = {"09": "رمضان", "10": "شوال (العيد)", "12": "ذي الحجة", "01": "محرم"}
DAYS = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]


def load() -> dict:
    return json.loads(STATE.read_text(encoding="utf-8"))


def save(state: dict) -> None:
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")


def plan(state: dict) -> list[dict]:
    """Every picture of every known month, in order of time."""
    out = []
    for month, start in state["months"].items():
        sure = month in state["confirmed"]
        first = date.fromisoformat(state["confirmed"].get(month, start))
        for p in state["pictures"]:
            m, d = p["hijri"].split("-")
            if month.endswith("-" + m):
                hh, mm = map(int, p.get("time", state["time"]).split(":"))
                due = datetime.combine(first + (int(d) - 1) * DAY, time(hh, mm), TZ)
                out.append({**p, "key": f"{month}/{p['file'][:-4]}", "due": due, "ready": sure or not p.get("sure")})
    return sorted(out, key=lambda x: x["due"])


def question(state: dict, month: str) -> tuple[datetime, list[date]]:
    """When to ask about the start of this month, and the days it can be."""
    start, m = date.fromisoformat(state["months"][month]), month[-2:]
    if m == "10":   # the evening of 29 Ramadan: tomorrow or the day after
        ramadan = state["confirmed"].get(month[:-2] + "09")
        first = date.fromisoformat(ramadan) + 29 * DAY if ramadan else start
        return datetime.combine(first - DAY, time(20), TZ), [first, first + DAY]
    return datetime.combine(start - DAY if m == "09" else start, time(20), TZ), [start - DAY, start, start + DAY]


def telegram(method: str, **body) -> dict:
    req = urllib.request.Request(f"https://api.telegram.org/bot{os.environ['TELEGRAM_BOT_TOKEN']}/{method}",
                                 data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)["result"]
    except urllib.error.HTTPError as exc:   # never print the address: the key is part of it
        raise SystemExit(f"::error::Telegram refused {method} ({exc.code})") from None
    except urllib.error.URLError:
        raise SystemExit("::error::Telegram could not be reached") from None


def day_name(d: date) -> str:
    return f"{DAYS[d.weekday()]} {d.day}/{d.month}"


def read_answers(state: dict) -> None:
    """The last button pressed for each month. Telegram keeps presses for 24 hours; nothing is taken off its list."""
    last = {}
    for u in telegram("getUpdates", timeout=0, allowed_updates=["message", "callback_query"]):
        q = u.get("callback_query") or {}
        parts = (q.get("data") or "").split("|")
        if len(parts) == 3 and parts[0] == "occasion" and str(q["from"]["id"]) == str(os.environ["TELEGRAM_CHAT"]).strip():
            last[parts[1]] = parts[2]
    for month, day in last.items():
        if month in state["months"] and state["confirmed"].get(month) != day:
            state["confirmed"][month] = day
            save(state)
            telegram("sendMessage", chat_id=int(os.environ["TELEGRAM_CHAT"]),
                     text=f"تمام ✅ أول {NAMES[month[-2:]]}: {day_name(date.fromisoformat(day))}. صور المناسبات تنزل على هذا التاريخ.")


def ask(state: dict, now: datetime) -> None:
    for month in state["months"]:
        if month[-2:] not in NAMES or month in state["confirmed"]:
            continue
        when, days = question(state, month)
        asked = state["asked"].get(month)
        if not when <= now < when + 9 * DAY or asked and now - datetime.fromisoformat(asked) < timedelta(hours=22):
            continue
        name = NAMES[month[-2:]]
        telegram("sendMessage", chat_id=int(os.environ["TELEGRAM_CHAT"]),
                 text=f"🌙 متى أول {name} حسب الإعلان الرسمي؟\nاضغط اليوم بعد الإعلان. الصور اللي تعتمد على التاريخ ما تنزل قبل جوابك.",
                 reply_markup={"inline_keyboard": [[{"text": day_name(d), "callback_data": f"occasion|{month}|{d}"}] for d in days]})
        state["asked"][month] = now.isoformat(timespec="minutes")
        save(state)
        print(f"asked about {month}")


def queue(state: dict, now: datetime) -> None:
    import post
    for p in plan(state):
        if p["key"] in state["posted"] or p["due"].date() < now.date() or p["due"] - now > AHEAD:
            continue
        if not p["ready"]:
            print(f"{p['key']} waits for the owner's answer about the month")
            continue
        due = max(p["due"], now + timedelta(minutes=15))   # a late answer: still today
        if due.date() != p["due"].date():
            continue
        if not post.url_ready(url := base() + p["file"], p["size"]):
            raise SystemExit(f"::error::{url} is not reachable")
        channel = post.find_channels().get("instagram")
        if not channel:
            raise SystemExit("::error::No Instagram channel is connected in Buffer")
        res = post.gql(post.CREATE_POST, {"input": {
            "channelId": channel["id"], "text": p["text"], "schedulingType": "automatic", "mode": "customScheduled",
            "dueAt": due.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"), "needsApproval": False,
            "assets": [{"image": {"url": url}}], "metadata": {"instagram": {"type": "story", "shouldShareToFeed": False}}}})["createPost"]
        if res.get("__typename") != "PostActionSuccess":
            raise SystemExit(f"::error::Buffer did not take the story: {res.get('message') or res}")
        state["posted"][p["key"]] = {"file": p["file"], "instagram": {"buffer_post_id": res["post"]["id"], "due": due.isoformat()}}
        save(state)
        print(f"{p['key']} will be posted as a story at {due:%Y-%m-%d %H:%M}")


def base() -> str:
    return os.environ["STORY_BASE_URL"].rstrip("/") + "/"


def run(now: datetime) -> None:
    sys.path.insert(0, str(ROOT))
    state = load()
    if not state["approved"]:
        print("The pictures are waiting for the owner's approval. Nothing was sent.")
        return
    if os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT"):
        try:
            read_answers(state)
            ask(state, now)
        except SystemExit as exc:   # the pictures that need no answer still go out
            print(exc)
            queue(state, now)
            raise
    queue(state, now)
    coming = [p for p in plan(state) if p["due"] > now and p["key"] not in state["posted"]]
    if coming:
        print(f"next: {coming[0]['key']} on {coming[0]['due']:%Y-%m-%d %H:%M}")


def check() -> None:
    sys.path.insert(0, str(ROOT))
    import post
    bad = [p["file"] for p in load()["pictures"] if not post.url_ready(base() + p["file"], p["size"])]
    channel = post.find_channels().get("instagram")
    telegram("getUpdates", timeout=0, allowed_updates=["message", "callback_query"])
    if bad or not channel:
        raise SystemExit(f"::error::pictures not reachable: {bad}, Instagram: {bool(channel)}")
    print(f"all {len(load()['pictures'])} pictures, Buffer's Instagram and Telegram are reachable")


if __name__ == "__main__":
    what = sys.argv[1:]
    if what == ["run"]:
        run(datetime.now(TZ))
    elif what == ["check"]:
        check()
    elif what == ["plan"]:
        for x in plan(load()):
            if x["due"] > datetime.now(TZ):
                print(f"{x['due']:%a %Y-%m-%d %H:%M}  {x['key']}{'' if x['ready'] else '  (after the answer)'}")
    else:
        sys.exit(__doc__)
