"""Plays 60 days in a copy with pretend videos. Nothing is posted.   python maker/test_keep_ready.py"""
import json
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

import keep_ready as k


def world(ready):
    r = Path(tempfile.mkdtemp())
    for d in ("quran", "hadith/drafts", "hadith/videos", "hadith-render/meta"):
        (r / d).mkdir(parents=True)
    k.write(r / "config.json", {"post_time": "21:00"}, 1)
    k.write(r / "hadith/config.json", {"post_time": "18:00"}, 1)
    k.write(r / "quran/drafts.json", [], 1)
    for a in ("quran", "hadith"):
        days = [(START.date() + timedelta(days=i + 1)).isoformat() for i in range(ready)]
        k.write(k.base(r, a) / "schedule.json", {"other": "kept", "videos": [{"date": d, "file": f"old-{d}.mp4", "size": 1, "caption": "x", "kind": "regular"} for d in days]}, 1)
    return r


def new_video(r, a, n):
    if a == "quran":
        f = r / "quran/drafts.json"
        k.write(f, [*k.read(f, []), {"file": f"q{n}.mp4", "size": 7, "caption": "c", "kind": "regular", "plan_id": str(n)}], 1)
    else:
        (r / f"hadith/drafts/hadith-n{n}-h1.mp4").write_bytes(b"1234567")
        k.write(r / f"hadith-render/meta/n{n}.json", {"caption": "c"}, 1)


START = datetime(2027, 1, 1, 22, 47, tzinfo=k.TZ)


def play(ready, days=60, fails=lambda day, a, tries: False, act=lambda r, day: None):
    """Checks at 09:17, 22:47 and 23:47 and after every new video, which is there 12 minutes later."""
    r, n, low, made, auto = world(ready), 0, {"quran": 99, "hadith": 99}, {"quran": {}, "hadith": {}}, []
    for day in range(days):
        for a in low:            # the lowest moment: just after today's video went out
            low[a] = min(low[a], k.ready(r, a, START.replace(hour=21, minute=1) + timedelta(days=day)))
        for hour, minute in ((22, 47), (23, 47), (33, 17)):
            now = START.replace(hour=0, minute=0) + timedelta(days=day, hours=hour, minutes=minute)
            said, make = k.check(r, now, set())
            auto += [s for s in said if "approved" in s]
            key = now.date().isoformat()
            while make:
                for a in make:
                    tries = made[a].setdefault(key, [])
                    assert not any(tries), "a second video on the same day"
                    tries.append(0)
                    if not fails(day, a, len(tries)):
                        for _ in range(make[a]):
                            n += 1
                            new_video(r, a, n)
                        tries[-1] = 1
                now += timedelta(minutes=12)
                said, make = k.check(r, now, set())
                auto += [s for s in said if "approved" in s]
        act(r, day)
    for a in ("quran", "hadith"):
        s = k.read(k.base(r, a) / "schedule.json", {})
        dates = [e["date"] for e in s["videos"]]
        assert s["other"] == "kept" and len(dates) == len(set(dates)) and dates == sorted(dates)
        assert all(sum(v) <= 1 and len(v) <= 2 for v in made[a].values())
    return low, made, auto, r


low, made, auto, r = play(12)
assert low == {"quran": 5, "hadith": 5}, low
assert not made["hadith"].get("2027-01-01") and auto
low, *_ = play(12, fails=lambda day, a, t: t == 1)          # the first try of every day fails
assert min(low.values()) >= 5, low
low, *_ = play(2)                                            # starts too low: climbs back
s = k.ready(_[-1], "hadith", START + timedelta(days=59))
assert s >= 5, s


def refuse(r, day):                                          # the owner refuses one video a week
    f = r / "quran/drafts.json"
    if day % 7 == 3 and k.read(f, []):
        k.write(f, k.read(f, [])[1:], 1)


low, *_ = play(12, act=refuse)
assert low["quran"] >= 4, low
print("one refused a week, lowest:", low["quran"])
r = world(9)                                                 # more than 5 ready: never without the owner
new_video(r, "quran", 1), new_video(r, "hadith", 1)
for h in range(0, 60, 6):
    said, make = k.check(r, START + timedelta(hours=h), set())
    assert not make and not any("approved" in x for x in said), said
r = world(5)                                                 # exactly 5: only after 24 hours
new_video(r, "hadith", 1), new_video(r, "quran", 1)
k.check(r, START, set())
assert not any("approved" in x for x in k.check(r, START + timedelta(hours=12), set())[0][:1]) and k.waiting(r, "hadith")
later = START + timedelta(hours=24)
assert k.ready(r, "hadith", later) == 4
said, _ = k.check(r, later, {"hadith"})
assert not k.waiting(r, "hadith") and (r / "hadith/videos/hadith-n1-h1.mp4").exists() and k.ready(r, "hadith", later) == 5 and "hadith" not in _
print("keep 5 ready: all checks passed")
