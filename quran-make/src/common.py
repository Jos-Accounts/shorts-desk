"""Shared paths, config and small helpers for the quran-shorts pipeline."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
CACHE = ROOT / "cache"
CONTENT = ROOT / "content"
ASSETS = ROOT / "assets"
FONT_FILE = ASSETS / "fonts" / "AmiriQuran-Regular.ttf"
OUTPUT = ROOT / "output"
READY = OUTPUT / "ready"
POSTED = OUTPUT / "posted"
TEST = OUTPUT / "test"
PLAN_CSV = CONTENT / "plan.csv"
USER_AGENT = "quran-shorts-pipeline/1.0 (personal project; contact: owner)"

W, H = 1080, 1920
FPS = 30
MIN_DURATION = 20.0
MAX_DURATION = 60.0

# Reciters: everyayah.com folder names (Hafs an Asim murattal recitations).
RECITERS = {
    "alafasy": {
        "folder": "Alafasy_128kbps",
        "name": "Mishary Rashid Alafasy",
        "name_ar": "مشاري راشد العفاسي",
        "hashtag": "#mishary_alafasy",
    },
    "minshawi": {
        "folder": "Minshawy_Murattal_128kbps",
        "name": "Mohamed Siddiq Al-Minshawi",
        "name_ar": "محمد صديق المنشاوي",
        "hashtag": "#minshawi",
    },
    "husary": {
        "folder": "Husary_128kbps",
        "name": "Mahmoud Khalil Al-Husary",
        "name_ar": "محمود خليل الحصري",
        "hashtag": "#husary",
    },
    "abdulbasit": {
        "folder": "Abdul_Basit_Murattal_192kbps",
        "name": "Abdul Basit Abdus-Samad",
        "name_ar": "عبد الباسط عبد الصمد",
        "hashtag": "#abdulbasit",
    },
    "maher": {  # retired from the plan: Quran.com has no word timings for him (see DECISIONS.md)
        "folder": "MaherAlMuaiqly128kbps",
        "name": "Maher Al-Muaiqly",
        "name_ar": "ماهر المعيقلي",
        "hashtag": "#maher_almuaiqly",
    },
    "shatri": {
        "folder": "Abu_Bakr_Ash-Shaatree_128kbps",
        "name": "Abu Bakr Al-Shatri",
        "name_ar": "أبو بكر الشاطري",
        "hashtag": "#abu_bakr_al_shatri",
    },
    "ghaith": {   # no per-ayah files anywhere: cut from his long recordings (content/recordings.csv)
        "folder": None,
        "name": "Ghaith Samrin",
        "name_ar": "غيث سمرين",
        "hashtag": "#ghaith_samrin",
    },
    "omar": {     # cut from his YouTube recordings (content/recordings.csv)
        "folder": None,
        "name": "Omar Bin Diaa Al-Din",
        "name_ar": "عمر بن ضياء الدين",
        "hashtag": "#omar_diaa_aldeen",
    },
    "qarni": {    # cut from his Ramadan recordings at Al-Safwa mosque (content/recordings.csv)
        "folder": None,
        "name": "Muhammad Al-Qarni",
        "name_ar": "محمد القرني",
        "hashtag": "#muhammad_alqarni",
    },
    "gamal": {    # cut from his YouTube recordings (content/recordings.csv)
        "folder": None,
        "name": "Mahmoud Gamal",
        "name_ar": "محمود جمال",
        "hashtag": "#mahmoud_gamal",
    },
}

# Reciters whose audio comes from long recordings listed in content/recordings.csv (src/local_reciter.py)
LOCAL_RECITERS = {"ghaith", "omar", "qarni", "gamal"}
RECORDINGS_CSV = CONTENT / "recordings.csv"

# Quran.com recitation ids (per-ayah audio with word-level timings, Hafs an Asim murattal).
QURAN_COM_RECITATION = {"abdulbasit": 2, "husary": 6, "alafasy": 7, "minshawi": 9, "shatri": 4}

FONT_QURAN = ASSETS / "fonts" / "UthmanicHafs1Ver18.ttf"   # KFGQPC Uthmanic Hafs (matches qpc_hafs text)
FONT_UI = FONT_FILE                                         # Amiri Quran for non-Quran Arabic (credit line)

SURAH_NAMES_EN = {}  # filled from API responses at runtime (englishName)


def load_env() -> None:
    """Load KEY=VALUE pairs from .env in the project root (no external dependency)."""
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def ffmpeg_bin() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    # winget install location used on this machine
    guess = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/WinGet/Packages"
    for p in guess.glob("Gyan.FFmpeg*/**/bin/ffmpeg.exe"):
        return str(p)
    raise RuntimeError("ffmpeg not found on PATH")


def ffprobe_bin() -> str:
    return str(Path(ffmpeg_bin()).with_name("ffprobe" + Path(ffmpeg_bin()).suffix))


def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, check=True, capture_output=True, text=True, **kw)


def probe(path: Path) -> dict:
    out = run([ffprobe_bin(), "-v", "error", "-print_format", "json",
               "-show_format", "-show_streams", str(path)]).stdout
    return json.loads(out)


def duration_of(path: Path) -> float:
    return float(probe(path)["format"]["duration"])


def ayah_ref(surah: int, ayah: int) -> str:
    return f"{surah:03d}{ayah:03d}"


def make_qa_sheet(qa_dir: Path, names=("f1", "f2", "f3", "f4"), long_edge: int = 1568) -> Path:
    """Tile the QA frames 2x2 into one JPEG (qa_sheet.jpg next to qa_frames/).

    Reviewing one sheet costs about a quarter of the image tokens of reading
    the four full-size PNGs. The PNGs are kept for close checks.
    """
    from PIL import Image

    frames = [Image.open(qa_dir / f"{n}.png").convert("RGB") for n in names]
    w, h = frames[0].size
    sheet = Image.new("RGB", (w * 2, h * 2))
    for i, im in enumerate(frames):
        sheet.paste(im.resize((w, h)), ((i % 2) * w, (i // 2) * h))
    sheet.thumbnail((long_edge, long_edge))
    out = qa_dir.parent / "qa_sheet.jpg"
    sheet.save(out, quality=85)
    return out
