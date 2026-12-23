#!/usr/bin/env python3
"""The owner's morning message on Telegram, 09:30 Riyadh: a link to the ideas of the day.

  python phone-data/morning.py wait    sleep until 09:30 when it is less than 75 minutes away
  python phone-data/morning.py         send it (TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT, IDEAS_LINK, and MORNING_NOTE if there is news)
"""
import os
import sys
import time
from datetime import datetime

from nightly import DAYS, TZ, day_name, send


def seconds_left(now: datetime) -> float:
    left = (now.replace(hour=9, minute=30, second=0, microsecond=0) - now).total_seconds()
    return left if 0 < left < 75 * 60 else 0


def note(now: datetime, text: str) -> str:
    """News for one morning, from the MORNING_NOTE secret: "YYYY-MM-DD|text". On any other day: nothing."""
    day, _, words = text.partition("|")
    return f"\n\n{words.strip()}" if day.strip() == now.date().isoformat() and words.strip() else ""


def message(now: datetime, link: str, news: str = "") -> str:
    return f"☀️ صباح الخير، {DAYS[now.weekday()]} {day_name(now.date().isoformat())}\n\n💡 *أفكار اليوم*\nيمين نعم، يسار لا:\n{link}{note(now, news)}"


if __name__ == "__main__":
    if sys.argv[1:] == ["wait"]:
        time.sleep(seconds_left(datetime.now(TZ)))
    else:
        link = os.environ.get("IDEAS_LINK") or sys.exit("::error::The IDEAS_LINK secret is missing on GitHub.")
        send(message(datetime.now(TZ), link, os.environ.get("MORNING_NOTE", "")))
