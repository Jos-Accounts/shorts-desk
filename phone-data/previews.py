#!/usr/bin/env python3
"""Small copies of the Quran videos, so the phone app can play them.

The full files are release files. GitHub sends those as a download (attachment, no video type), and
phones refuse to play them inside a page. The copies live alone on the branch `previews`, which is
always one single commit, so the project does not grow. The full files are not touched.

  python phone-data/previews.py <folder with the previews branch>
"""
import json
import os
import subprocess
import sys
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(sys.argv[1])
URL = f"https://github.com/{os.environ['GITHUB_REPOSITORY']}/releases/download/videos/"


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    since = (datetime.now(timezone(timedelta(hours=3))) - timedelta(days=1)).date().isoformat()
    videos = sorted((e for e in read(ROOT / "schedule.json")["videos"] if e["date"][:10] >= since), key=lambda e: e["date"])
    wanted = [e["file"] for e in read(ROOT / "quran" / "drafts.json") + videos]   # what waits for review comes first
    for old in OUT.glob("*.mp4"):
        if old.name not in wanted:
            old.unlink()
    bad = 0
    for name in dict.fromkeys(wanted):
        out, tmp = OUT / name, Path("full.mp4")
        if out.exists():
            continue
        try:
            subprocess.run(["curl", "-fsSL", "--retry", "4", "-o", str(tmp), URL + urllib.parse.quote(name)], check=True)
            subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-i", str(tmp), "-vf", "scale=720:-2", "-c:v", "libx264", "-preset", "veryfast",
                            "-crf", "27", "-maxrate", "1500k", "-bufsize", "3000k", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
                            "-movflags", "+faststart", "new.mp4"], check=True)
            Path("new.mp4").replace(out)
            print(f"{name}: {out.stat().st_size / 1e6:.1f} MB", flush=True)
        except subprocess.CalledProcessError as exc:
            bad += 1
            print(f"::error::No phone copy of {name}: {exc}", flush=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
