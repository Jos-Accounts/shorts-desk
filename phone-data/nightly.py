#!/usr/bin/env python3
"""The owner's evening message on Telegram: did today's videos go out, how many are left, what needs them.

  python phone-data/nightly.py --show     print it
  python phone-data/nightly.py            send it (TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT)
"""
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "maker"))
from keep_ready import KEEP, TZ, WAIT, base, read, ready, waiting  # noqa: E402

NAMES = {"quran": "القرآن", "hadith": "الحديث"}
PLATFORMS = {"instagram": "إنستغرام", "tiktok": "تيك توك"}
DAYS = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]
MONTHS = "يناير فبراير مارس أبريل مايو يونيو يوليو أغسطس سبتمبر أكتوبر نوفمبر ديسمبر".split()


def day_name(iso: str) -> str:
    d = datetime.fromisoformat(iso)
    return f"{d.day} {MONTHS[d.month - 1]}"


def today_lines(root: Path, account: str, now: datetime, posts: dict) -> list[str]:
    rec, today = read(base(root, account) / "posted.json", {}).get(now.date().isoformat(), {}), []
    if not rec:
        return [f"❌ {NAMES[account]}: ما فيه فيديو انرسل اليوم"]
    fresh = now - datetime.fromisoformat(posts.get("at", "2000-01-01T00:00:00+00:00").replace("Z", "+00:00")) < timedelta(hours=1)
    for p, label in PLATFORMS.items():
        r = rec.get(p)
        link = posts.get("links", {}).get(p, {}).get(rec["file"])
        due = datetime.fromisoformat(r["due"]) if r and r.get("due") else None
        if not r:
            today.append(f"❌ {label}: ما انرسل")
        elif due and due > now:
            today.append(f"🕘 {label}: موعده {due.astimezone(TZ):%H:%M}")
        elif link:
            today.append(f"✅ {label}: نزل\n{link}")
        elif account == "quran" and fresh and "queued" in posts:
            stuck = any(abs((datetime.fromisoformat(q.replace("Z", "+00:00")) - due).total_seconds()) < 120 for q in posts["queued"].get(p, [])) if due else False
            today.append(f"❌ {label}: عالق في Buffer" if stuck else f"✅ {label}: نزل")
        else:
            today.append(f"❔ {label}: انرسل، بس ما تأكدت إنه نزل")
    return [f"*{NAMES[account]}*", *today]


def message(root: Path, now: datetime, failed: list[str]) -> str:
    posts, stats = read(root / "phone-data" / "posts.json", {}), read(root / "phone-data" / "stats.json", {}).get("days", {})
    seen = read(root / "keep-ready.json", {})
    out = [f"🎬 خلاصة {DAYS[now.weekday()]} {day_name(now.date().isoformat())}", ""]
    for a in NAMES:
        out += [*today_lines(root, a, now, posts), ""]
    out.append("*الجاهز للنشر*")
    review, trouble = [], []
    for a, name in NAMES.items():
        n = ready(root, a, now)
        last = max((e["date"][:10] for e in read(base(root, a) / "schedule.json", {"videos": []})["videos"]), default="")
        out.append(f"{'🟢' if n > KEEP else '🟡' if n == KEEP else '🔴'} {name}: {n} فيديو" + (f"، لين {day_name(last)}" if n else ""))
        drafts = waiting(root, a)
        if drafts:
            line = f"⏳ {name}: {len(drafts)}"
            if n <= KEEP + 1:
                first = min(datetime.fromisoformat(seen.get(a, {}).get("seen", {}).get(f, now.isoformat())) for f in drafts) + WAIT
                line += f"، يوافق عليه لحاله بعد {day_name(first.date().isoformat())} {first:%H:%M} إذا ما قررت"
            review.append(line)
    if review:
        out += ["", "*ينتظر موافقتك*", *review]
    trouble += [f"⚠️ {w}: وقف قبل ما يكمل" for w in failed]
    trouble += [f"⚠️ {p}" for p in read(root / "hadith" / "health.json", {}).get("problems", [])]
    if trouble:
        out += ["", "*يحتاج انتباه*", *trouble]
    fans, days = [], sorted(stats)
    for a, name in NAMES.items():
        for p, label in PLATFORMS.items():
            have = [d for d in days if stats[d].get(a, {}).get(p, {}).get("followers") is not None]
            if have:
                now_n = stats[have[-1]][a][p]["followers"]
                diff = now_n - stats[have[-2]][a][p]["followers"] if len(have) > 1 else 0
                fans.append(f"👥 {name}، {label}: {now_n}" + (f" ({diff:+d})" if diff else ""))
    if fans:
        out += ["", "*المتابعين*", *fans]
    return "\n".join([*out, "", "https://jos-accounts.github.io/shorts-desk/"])


def failed_today(now: datetime) -> list[str]:
    """Makers whose last run of today failed."""
    if not os.environ.get("GH_REPO"):
        return []
    out = []
    for a, name in NAMES.items():
        r = subprocess.run(["gh", "run", "list", "-w", f"make-{a}.yml", "-b", "main", "-L", "1", "--json", "conclusion,createdAt"], capture_output=True, text=True, check=True)
        for run in json.loads(r.stdout):
            if run["conclusion"] == "failure" and now - datetime.fromisoformat(run["createdAt"].replace("Z", "+00:00")) < timedelta(hours=24):
                out.append(f"عمل فيديو {name}")
    return out


def send(text: str) -> None:
    key, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT")
    if not key or not chat:
        print("::warning::The evening message was not sent: the Telegram key is not saved on GitHub yet.")
        return
    body = {"chat_id": int(chat), "text": re.sub(r"\*(.+?)\*", r"<b>\1</b>", text.replace("&", "&amp;").replace("<", "&lt;")), "parse_mode": "HTML",
            "link_preview_options": {"is_disabled": True}}
    req = urllib.request.Request(f"https://api.telegram.org/bot{key}/sendMessage", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=60).read()
        print("sent")
    except urllib.error.HTTPError as exc:   # never print the address: the key is part of it
        raise SystemExit(f"::error::Telegram did not accept the evening message ({exc.code}).") from None
    except urllib.error.URLError:
        raise SystemExit("::error::Telegram could not be reached.") from None


if __name__ == "__main__":
    moment = datetime.now(TZ)
    words = message(ROOT, moment, failed_today(moment))
    if "--show" in sys.argv:
        print(words)
    else:
        send(words)
