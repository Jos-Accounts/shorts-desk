"""python maker/test_verify.py     the text rules on real entries, one letter changed at a time (needs the network)"""
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "hadith-render")]
import render  # noqa: E402
import verify as v  # noqa: E402

ROOT = HERE.parent
q = [e for e in json.loads((ROOT / "schedule.json").read_text(encoding="utf-8"))["videos"]]
for e in q:
    assert v.quran_text(e["file"], e["caption"])[0] == [], e["file"]
e = q[-1]
verse = re.search("﴾(.+?)﴿", e["caption"], re.S)[1]
letter = next(i for i in range(10, len(verse)) if "\u0628" <= verse[i] <= "\u064a")
vowel = next(i for i in range(10, len(verse)) if verse[i] == "\u064e")
for i, new in ((letter, "ث" if verse[letter] != "ث" else "ت"), (vowel, "\u0650"), (letter, "")):
    assert v.quran_text(e["file"], e["caption"].replace(verse, verse[:i] + new + verse[i + 1:]))[0], i
assert v.quran_text(e["file"], e["caption"].replace(verse, " ".join(verse.split()[:-1])))[0]        # a word lost
assert v.quran_text("2026-01-01_31-99.mp4", e["caption"])[0]

meta = json.loads((ROOT / "hadith-render/meta/m201.json").read_text(encoding="utf-8"))
cap, said = meta["caption"], v.spoken_lines("m201")
assert len(said) == 2 and v.hadith_text(cap, said) == ([], "https://sunnah.com/muslim:201"), v.hadith_text(cap, said)
assert v.hadith_text(cap.replace("دَعْوَتِي", "دَعْوَتَنَا"), said)[0]
assert v.hadith_text(cap, [said[0], said[1].replace("شَفَاعَةً", "رَحْمَةً")])[0]                      # only on the screen
assert v.hadith_text(cap.replace("٢٠١", "٩٩٩٩٩"), said)[0]
print("text rules: all checks passed")

# checked(): a faulty video is made twice, then set aside; a wrong text is never made
with tempfile.TemporaryDirectory() as t:
    t, real = Path(t), ROOT
    for d in ("hadith-render/meta", "hadith-voice/out", "hadith/drafts"):
        (t / d).mkdir(parents=True)
    shutil.copy(real / "hadith-render/meta/m201.json", t / "hadith-render/meta")
    shutil.copy(real / "hadith-voice/out/m201.json", t / "hadith-voice/out")
    out, made = t / "hadith/drafts/hadith-m201-h1.mp4", []
    v.ROOT, render.ROOT, render.HERE = t, t, t / "hadith-render"
    render.render = lambda n: (made.append(n), out.write_bytes(b"x"))
    look, v.faults = v.faults, lambda p: [] if len(made) == 2 else ["black"]
    assert render.checked("m201") and len(made) == 2 and out.exists()
    made.clear(), out.unlink()
    v.faults = lambda p: ["black"]
    assert not render.checked("m201") and len(made) == 2 and not out.exists()
    assert json.loads((t / "hadith/on-hold.json").read_text(encoding="utf-8")) == ["m201"]
    made.clear()
    (t / "hadith-render/meta/m201.json").write_text(json.dumps({**meta, "caption": cap.replace("«", "«كلمة ")}), encoding="utf-8")
    assert not render.checked("m201") and not made
print("remake and set aside: all checks passed")
