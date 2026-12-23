"""python phone-data/test_alert.py    alert.py and the Friday story, with a pretend Buffer"""
import json
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent / "quran-make")]
import alert
import story

T = Path(tempfile.mkdtemp())
(T / "quran").mkdir(); (T / "hadith").mkdir()
alert.ROOT = T


def put(name, data):
    (T / name).write_text(json.dumps(data), encoding="utf-8")


def now(text):
    return datetime.fromisoformat(text).replace(tzinfo=alert.TZ)


def ask(status=None, **more):
    return lambda account, platforms: {"q1": {"status": status, **more}, "q2": {"status": "sent"}} if status else {"q2": {"status": "sent"}}


def rec(pid, due):
    return {"buffer_post_id": pid, "due": due + "+03:00"}


put("config.json", {"post_time": "21:00"}); put("hadith/config.json", {"post_time": "18:00"})
put("posted.json", {"2026-12-24": {"file": "a.mp4", "instagram": rec("q1", "2026-12-24T21:00:00"), "tiktok": rec("q2", "2026-12-24T21:00:00")}})
put("hadith/posted.json", {})
put("quran/stories.json", {"approved": True, "time": "09:00", "videos": [], "posted": {}})
soon, later = now("2026-12-24T21:11:00"), now("2026-12-24T21:31:00")
assert alert.check("quran", soon, ask("sent")) == []
assert alert.check("quran", soon, ask("sending")) == []                                   # too early to say
assert "عالق" in alert.check("quran", later, ask("scheduled"))[0][1]
assert "bad video" in alert.check("quran", soon, ask("error", error={"message": "bad video"}))[0][1]
assert "مو موجود" in alert.check("quran", later, ask())[0][1]
assert len(alert.check("quran", later, ask())) == 1                                         # TikTok went out
assert alert.check("quran", now("2026-12-24T20:00:00"), ask()) == []                       # before the post time
assert alert.check("hadith", now("2026-12-24T18:20:00")) == [] and alert.check("hadith", now("2026-12-24T18:30:00"))[0][0] == "hadith-2026-12-24"
assert any(k == "story-2026-12-25" for k, _ in alert.check("quran", now("2026-12-25T09:30:00"), ask("sent")))
assert not any(k.startswith("story") for k, _ in alert.check("quran", now("2026-12-26T09:30:00"), ask("sent")))
assert 3500 < alert.wait(now("2026-12-24T20:11:00")) <= 3600 and alert.wait(now("2026-12-24T18:41:00")) == 0
assert alert.wait(now("2026-12-25T08:11:00")) > 0 and alert.wait(now("2026-12-24T08:11:00")) == 0

assert story.next_friday(now("2026-12-24T19:17:00"), "09:00") == now("2026-12-25T09:00:00")
assert story.next_friday(now("2026-12-25T06:17:00"), "09:00") == now("2026-12-25T09:00:00")
assert story.next_friday(now("2026-12-25T08:55:00"), "09:00") == now("2027-01-01T09:00:00")   # too late: next week
assert story.next_friday(now("2026-12-26T10:00:00"), "09:00") == now("2027-01-01T09:00:00")
print("all fine")
