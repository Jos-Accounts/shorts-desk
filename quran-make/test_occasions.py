"""python quran-make/test_occasions.py    a whole Hijri year hour by hour, with a pretend Buffer and Telegram"""
import json
import os
import sys
import tempfile
import types
from datetime import datetime, timedelta
from pathlib import Path

import occasions as o

real = o.load()
o.STATE = Path(tempfile.mkdtemp()) / "o.json"
os.environ.update(STORY_BASE_URL="https://x", TELEGRAM_BOT_TOKEN="t", TELEGRAM_CHAT="7")
for p in real["pictures"]:
    assert (o.ROOT / "quran" / "occasions" / p["file"]).stat().st_size == p["size"], p["file"]


def year(answers: dict, who=7) -> dict:
    """answers: month -> which button (index), pressed two hours after the question. Returns file -> local time posted."""
    sent, presses, clock = {}, [], [None]

    def buffer(q, v):
        v = v["input"]
        f = v["assets"][0]["image"]["url"].split("/")[-1]
        assert f not in sent, f"{f} twice"
        sent[f] = (datetime.fromisoformat(v["dueAt"].replace("Z", "+00:00")) + timedelta(hours=3)).strftime("%m-%d %H:%M")
        return {"createPost": {"__typename": "PostActionSuccess", "post": {"id": f}}}

    def telegram(method, **b):
        if method == "getUpdates":
            return [{"callback_query": {"from": {"id": who}, "data": d}} for t, d in presses if t <= clock[0] < t + timedelta(hours=24)]
        for row in [b["reply_markup"]["inline_keyboard"]] if "reply_markup" in b else []:
            month = row[0][0]["callback_data"].split("|")[1][-2:]
            if month in answers:
                presses.append((clock[0] + timedelta(hours=2), row[answers[month]][0]["callback_data"]))
    sys.modules["post"] = types.SimpleNamespace(url_ready=lambda u, s: True, find_channels=lambda: {"instagram": {"id": "c"}}, CREATE_POST="", gql=buffer)
    o.telegram = telegram
    o.save({**real, "confirmed": {}, "asked": {}, "posted": {}})
    clock[0] = datetime(2027, 1, 1, 0, 23, tzinfo=o.TZ)
    while clock[0].month < 7:
        o.run(clock[0])
        clock[0] += timedelta(hours=2)
    return {k[:2]: v for k, v in sent.items()}


sys.stdout = open(os.devnull, "w")
normal = year({"09": 1, "10": 0, "12": 1, "01": 1})
late = year({"09": 1, "10": 1, "12": 2, "01": 2})
early = year({"09": 0, "10": 1, "12": 0, "01": 0})
silent = year({})
stranger = year({"09": 1, "10": 0, "12": 1, "01": 1}, who=8)
sys.stdout = sys.__stdout__
print(json.dumps(normal))
assert normal == {"01": "01-09 20:00", "02": "02-03 20:00", "03": "02-08 20:00", "04": "02-27 20:00", "05": "03-05 20:00", "06": "03-06 20:00", "07": "03-09 08:00",
                  "08": "03-12 20:00", "09": "05-07 20:00", "10": "05-11 20:00", "11": "05-14 20:00", "12": "05-16 08:00", "13": "05-17 20:00", "14": "06-06 20:00", "15": "06-13 20:00"}
assert late["07"] == "03-10 08:00" and late["11"] == "05-15 20:00" and late["12"] == "05-17 08:00" and late["15"] == "06-14 20:00"
assert early["03"] == "02-07 22:38", early                                            # answered at 22: still goes out that evening
assert early["05"] == "03-04 20:00" and early["07"] == "03-09 08:00" and early["11"] == "05-13 20:00" and early["15"] == "06-12 20:00"
assert not {"05", "07", "11", "12", "13", "15"} & set(silent) and len(silent) == 9     # no answer: nothing that could be wrong
assert stranger == silent                                                             # only the owner's press counts
print("all fine")
