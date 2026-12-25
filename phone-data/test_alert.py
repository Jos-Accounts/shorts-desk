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
put("quran/stories.json", {"approved": True, "time": "20:00", "pictures": [], "posted": {"2026-12-24": {"file": "s.jpg"}}})
soon, later = now("2026-12-24T21:11:00"), now("2026-12-24T21:31:00")
assert alert.check("quran", soon, ask("sent")) == []
assert alert.check("quran", soon, ask("sending")) == []                                   # too early to say
assert "عالق" in alert.check("quran", later, ask("scheduled"))[0][1]
assert "bad video" in alert.check("quran", soon, ask("error", error={"message": "bad video"}))[0][1]
assert "مو موجود" in alert.check("quran", later, ask())[0][1]
assert len(alert.check("quran", later, ask())) == 1                                         # TikTok went out
assert alert.check("quran", now("2026-12-24T20:00:00"), ask()) == []                       # before the post time
assert alert.check("hadith", now("2026-12-24T18:20:00")) == [] and alert.check("hadith", now("2026-12-24T18:30:00"))[0][0] == "hadith-2026-12-24"
put("quran/stories.json", {"approved": True, "time": "20:00", "pictures": [], "posted": {}})
assert any(k == "story-2026-12-24" for k, _ in alert.check("quran", now("2026-12-24T20:30:00"), ask("sent")))
assert not any(k.startswith("story") for k, _ in alert.check("quran", now("2026-12-25T20:30:00"), ask("sent")))
occ = {"approved": True, "time": "20:00", "months": {"1448-08": "2027-01-09"}, "confirmed": {}, "posted": {},
       "pictures": [{"file": "a.jpg", "hijri": "08-01", "text": "شعبان"}]}
put("quran/occasions.json", occ)
assert not any("شعبان" in w for _, w in alert.check("quran", now("2027-01-09T20:10:00"), ask("sent")))
assert any("شعبان" in w for _, w in alert.check("quran", now("2027-01-09T21:11:00"), ask("sent")))       # not handed over
put("quran/occasions.json", {**occ, "posted": {"1448-08/a": {"file": "a.jpg", "instagram": rec("q3", "2027-01-09T20:00:00")}}})
assert ["q3"] == [k for k, _ in alert.check("quran", now("2027-01-09T20:40:00"), ask("sent"))]            # handed over, lost in Buffer
(T / "quran/occasions.json").unlink()
assert 3500 < alert.wait(now("2026-12-24T20:11:00")) <= 3600 and alert.wait(now("2026-12-24T18:41:00")) == 0
assert 3500 < alert.wait(now("2026-12-24T19:11:00")) <= 3600 and alert.wait(now("2026-12-25T19:11:00")) == 0

assert story.next_story(now("2026-12-24T09:17:00"), "20:00") == now("2026-12-24T20:00:00")
assert story.next_story(now("2026-12-24T19:55:00"), "20:00") == now("2026-12-31T20:00:00")   # too late: next week
assert story.next_story(now("2026-12-25T10:00:00"), "20:00") == now("2026-12-31T20:00:00")

# the whole hand-over, with a pretend poster
import os, types
sent = []
sys.modules["post"] = types.SimpleNamespace(url_ready=lambda u, s: True, find_channels=lambda: {"instagram": {"id": "c"}}, CREATE_POST="",
    gql=lambda q, v: (sent.append(v["input"]), {"createPost": {"__typename": "PostActionSuccess", "post": {"id": str(len(sent))}}})[1])
os.environ["STORY_BASE_URL"] = "https://x/"
story.STATE = T / "s.json"
put("s.json", {"approved": False, "time": "20:00", "pictures": [{"file": "a.jpg", "size": 1}, {"file": "b.jpg", "size": 1}], "posted": {}})
story.queue(now("2026-12-24T09:17:00")); assert not sent                                    # not approved
put("s.json", {**story.load(), "approved": True})
for t in ("2026-12-24T09:17:00", "2026-12-24T14:23:00", "2026-12-28T09:00:00", "2026-12-31T09:17:00", "2027-01-07T09:17:00"):
    story.queue(now(t))
assert [x["assets"][0]["image"]["url"][-5:] for x in sent] == ["a.jpg", "b.jpg", "a.jpg"], sent
assert sent[0]["dueAt"] == "2026-12-24T17:00:00.000Z" and sent[0]["metadata"]["instagram"]["type"] == "story"
print("all fine")
