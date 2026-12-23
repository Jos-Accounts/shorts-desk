#!/usr/bin/env python3
"""New hadith videos, step 1: ideas and text. No account or key needed.

  python maker/hadith.py ideas 5     write 5 new entries (script + details)
  python maker/hadith.py ready       how many entries still wait for a voice or a video

The hadith itself is never written by the text model. It is copied word for word
from Sahih al-Bukhari or Sahih Muslim (open hadith-api data, same text and numbers
as sunnah.com). The model only chooses between hadiths and writes the short lines
around them; every answer is checked here, then by a second question to the model.
"""
from __future__ import annotations

import json
import random
import re
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import llm  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
META = ROOT / "hadith-render" / "meta"
SCRIPTS = ROOT / "hadith-voice" / "batch"
VOICES = ROOT / "hadith-voice" / "out"
REJECTED = ROOT / "hadith" / "rejected.json"   # names the owner did not want
HELD = ROOT / "hadith" / "on-hold.json"        # older texts set aside by the owner: the button makes a new video instead
API = "https://cdn.jsdelivr.net/gh/fawazahmed0/hadith-api@1/editions/{}.min.json"
BOOKS = {  # chapters about faith, worship, character, kindness, remembrance and the hereafter
    "bukhari": {2, 3, 8, 9, 10, 19, 24, 30, 46, 52, 59, 66, 70, 75, 78, 79, 80, 81},
    "muslim": {1, 2, 5, 6, 12, 13, 39, 45, 47, 48, 49, 53, 55},
}
SOURCE = {"bukhari": ("البخاري", "صحيح البخاري", "Sahih al-Bukhari"), "muslim": ("مسلم", "صحيح مسلم", "Sahih Muslim")}
# Topics that need a scholar's explanation or do not suit a 30-second video for everyone.
SKIP = re.compile(r"نكاح|زوج|امرأ|نساء|طلاق|حيض|جماع|فرج|قتل|سيف|غزو|جهاد|حرب|خمر|زنى|زنا|سرق|يهود|نصار|كافر|كفر|"
                  r"مشرك|دجال|عذاب|النار|جهنم|لعن|كلب|حمار|بول|غائط|ضراط|فساء|احتلم|جنابة|رقيق|عبدا|أمة|مملوك|حد |"
                  r"رجم|جلد|خنزير|شؤم|طيرة|سحر|شيطان|قريش|الأنصار|خليفة|أمير|الإمام|فتنة|الفتن|يأجوج|منافق|دينار|درهم|"
                  r"صاع|وسق|الذهب|الحرير|إزار|خف|نعل|التثاؤب|يبزق|يبصق|بصاق|نخام|ركعة|ركعتين|الركعة|خداج|قبر|القبر|شعر")
NARRATORS = {  # plain name in the chain -> how it is written on screen
    "أبي هريرة": "أبي هريرة رضي الله عنه", "أبو هريرة": "أبي هريرة رضي الله عنه", "أبا هريرة": "أبي هريرة رضي الله عنه",
    "عائشة": "عائشة رضي الله عنها", "أنس": "أنس بن مالك رضي الله عنه", "ابن عمر": "ابن عمر رضي الله عنهما",
    "عبد الله بن عمر": "ابن عمر رضي الله عنهما", "ابن عباس": "ابن عباس رضي الله عنهما",
    "عبد الله بن عمرو": "عبد الله بن عمرو رضي الله عنهما", "جابر بن عبد الله": "جابر بن عبد الله رضي الله عنهما",
    "جابر": "جابر بن عبد الله رضي الله عنهما", "أبي موسى": "أبي موسى الأشعري رضي الله عنه",
    "أبي سعيد الخدري": "أبي سعيد الخدري رضي الله عنه", "أبي سعيد": "أبي سعيد الخدري رضي الله عنه",
    "عثمان": "عثمان بن عفان رضي الله عنه", "عمر بن الخطاب": "عمر بن الخطاب رضي الله عنه",
    "أبي ذر": "أبي ذر رضي الله عنه", "سهل بن سعد": "سهل بن سعد رضي الله عنه", "سهل": "سهل بن سعد رضي الله عنه",
    "النعمان بن بشير": "النعمان بن بشير رضي الله عنهما", "أبي الدرداء": "أبي الدرداء رضي الله عنه",
    "معاذ بن جبل": "معاذ بن جبل رضي الله عنه", "أبي قتادة": "أبي قتادة رضي الله عنه",
    "أبي أيوب": "أبي أيوب الأنصاري رضي الله عنه", "أم سلمة": "أم سلمة رضي الله عنها",
    "البراء": "البراء بن عازب رضي الله عنهما", "حذيفة": "حذيفة بن اليمان رضي الله عنهما",
    "جرير": "جرير بن عبد الله رضي الله عنه", "أبي بكرة": "أبي بكرة رضي الله عنه",
    "عمران بن حصين": "عمران بن حصين رضي الله عنهما", "أبي مسعود": "أبي مسعود الأنصاري رضي الله عنه",
    "عقبة بن عامر": "عقبة بن عامر رضي الله عنه", "صهيب": "صهيب رضي الله عنه",
    "النواس بن سمعان": "النواس بن سمعان رضي الله عنه", "عياض بن حمار": "عياض بن حمار رضي الله عنه",
    "أبي شريح": "أبي شريح رضي الله عنه", "تميم الداري": "تميم الداري رضي الله عنه",
}
SCENES = {  # art from finished videos that shows nothing tied to its own hadith
    "duha": "bright morning street with palm trees, a man stands and then prays",
    "musalla": "inside a mosque with arches, a man sits in worship",
    "saa": "a mosque with a green dome in daylight, a man raises his hands in supplication",
    "tasbih": "sunset by the sea, a man sits remembering Allah",
    "bardayn": "dusk, a man kneels in prayer",
    "adhan": "sunset over a town with a minaret",
    "baqara": "night, an old man reads the Quran at home by a lamp",
    "ghusn": "a man walks a path between trees in daylight",
    "iyada": "an orchard and an open house, a man brings a gift to a visitor's bed",
    "hamd": "home, a man eats a simple meal of bread and dates",
    "makarih": "cold night, a man makes wudu beside a mosque",
    "tahlil": "green hills and trees in daylight, a man walks",
    "abwab": "courtyard with green doors and a water tap",
    "istighfar": "desert, a man walks carrying a heavy bag that becomes light",
    "juwayriya": "a room with a golden balance scale",
    "hawqala": "sunset hills with a glowing treasure chest",
    "nuzul": "quiet town at night under the stars",
}
MARKS = re.compile(r"[\u0610-\u061a\u064b-\u065f\u0670\u0640\u06d6-\u06ed]")
PROPHET = r"(?:رسول الله|النبي) صلى الله عليه وسلم"
SAID = re.compile(rf"(?:{PROPHET} ?(?:أنه )?(?:قال|يقول)?|(?:قال|يقول|فقال) (?:لي |لنا )?{PROPHET}) ?$")


def plain(text: str) -> str:
    """Letters only: no vowels or punctuation, spelling variants folded."""
    text = re.sub(r"[إأآٱ]", "ا", MARKS.sub("", text)).replace("ى", "ي")
    return re.sub(r"\s+", " ", re.sub(r"[^\u0621-\u064a ]", " ", text)).strip()


def tidy(text: str) -> str:
    """Same words, modern placing of the marks: لاَ -> لَا and شَىْءٍ -> شَيْءٍ."""
    text = re.sub(r"[\u200e\u200f\u202a-\u202e]", "", text)
    text = re.sub(r"ل([\u064b-\u0652]*)ا([\u064b\u064d-\u0652\u064e]+)", r"ل\1\2ا", text)
    text = re.sub(r"ى(?=[\u064c-\u0650\u0651\u0652])", "ي", text)
    text = re.sub(r"\s+([،.؟!:])", r"\1", re.sub(r"\s+", " ", text))
    return text.strip(" .،")


def arabic_digits(n) -> str:
    return str(n).translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩"))


def grams(text: str, n: int = 4) -> set[str]:
    w = plain(text).split()
    return {" ".join(w[i:i + n]) for i in range(max(1, len(w) - n + 1))}


def fetch(edition: str) -> list[dict]:
    for n in range(5):
        try:
            return json.loads(urllib.request.urlopen(API.format(edition), timeout=90).read())["hadiths"]
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(5 * 2 ** n)
    raise SystemExit(f"::error::Could not read the hadith collection: {last}")


AFTER_NAME = re.compile(r"^(?: (?:بن|ابن|مالك|الخدري|الأشعري|الأنصاري|الساعدي|عازب|اليمان|الخطاب|عفان|بشير|عبد|الله|عامر|حصين|جبل|سعد|ثابت|البدري|"
                        r"رضى|رضي|عنه|عنها|عنهما|أن|أنه|أنها|عن|قال|قالت|يقول|سمع|سمعت|سمعه|يحدث|يرفعه|رسول|النبي|نبي|صلى|عليه|وسلم|لي|كان|إن|زوج))*$")


def narrator(chain: str) -> str | None:
    """The companion: the known name that ends the chain (nobody else may stand after it)."""
    found = []
    for k, v in NARRATORS.items():
        for m in re.finditer(rf"(?:^| ){k}(?= |$)", chain):
            if AFTER_NAME.match(chain[m.end():]):
                found.append((len(k), v))
    if not found:
        return None
    best = max(found)[1]
    # "جابر بن سمرة", "عبد الله بن عمرو" and the like are other people than the short name
    return best if len({v for _, v in found}) == 1 else None


def pool() -> list[dict]:
    """Short sayings of the Prophet that stand between one pair of quotation marks."""
    out = []
    for book, chapters in BOOKS.items():
        english = {h["hadithnumber"]: h["text"] for h in fetch(f"eng-{book}")}
        for h in fetch(f"ara-{book}"):
            text = re.sub(r"[\u200e\u200f]", "", h["text"])
            if h["reference"]["book"] not in chapters or text.count('"') != 2:
                continue
            before, saying, after = text.split('"')
            saying = tidy(saying)
            words = saying.split()
            chain = re.sub(r"\s+", " ", MARKS.sub("", before)).strip(" ـ-،")
            if not 6 <= len(words) <= 34 or len(plain(after).split()) > 2 or "-" in saying or "ـ" in saying:
                continue
            if not SAID.search(re.sub(r"[^\u0621-\u064a ]", "", chain).strip()) or SKIP.search(MARKS.sub("", saying)):
                continue
            who = narrator(re.sub(r"\s+", " ", re.sub(r"[^\u0621-\u064a ]", " ", chain)))
            en = english.get(h["hadithnumber"], "")
            if not who or len(en) < 30:
                continue
            number = int(float(h.get("arabicnumber") or h["hadithnumber"]))
            out.append({"book": book, "number": number, "arabic": saying, "english": en[-600:], "narrator": who})
    return out


def used_grams() -> set[str]:
    out: set[str] = set()
    for f in SCRIPTS.glob("*.txt"):
        out |= grams(re.sub(r"\[.*?\]", "", f.read_text(encoding="utf-8")))   # whole text: a saying runs over several lines
    for e in json.loads((ROOT / "hadith" / "schedule.json").read_text(encoding="utf-8"))["videos"]:
        out |= grams("".join(re.findall(r"«(.+?)»", e["caption"], re.S)))
    return {g for g in out if len(g.split()) == 4 and "صلي الله عليه" not in g}


def is_new(saying: str, seen: set[str]) -> bool:
    mine = grams(saying)
    return len(mine & seen) / len(mine) < 0.2


DANGLING = {"ان", "من", "في", "علي", "الي", "عن", "لا", "ما", "لم", "لن", "الذي", "التي", "الذين", "او", "ثم", "حتي", "الا", "كل",
            "يا", "اذا", "هو", "هي", "ولا", "وان", "فان", "ومن", "احد", "بين", "غير", "كان", "لي", "ليس", "اي", "ولو", "لو", "بعد", "قبل", "مع"}


def cut_long(words: list[str], limit: int = 10) -> list[list[str]]:
    """Halve a long run of words where a speaker would breathe."""
    if len(words) <= limit:
        return [words]

    def score(i: int) -> float:
        joins = 4 if re.match(r"(?:وَ|فَ|ثُمَّ|أَوْ|إِلَّا|حَتَّى|وَإِ|فَإِ)", words[i]) else 0
        return joins - (20 if plain(words[i - 1]) in DANGLING else 0) - abs(i - len(words) / 2) * 0.7

    i = max(range(3, len(words) - 2), key=score)
    return cut_long(words[:i], limit) + cut_long(words[i:], limit)


def split_lines(saying: str) -> list[str]:
    """Cut a saying into spoken lines at its own commas, then at natural breaths."""
    out = [" ".join(w) for part in re.findall(r"[^،؟!:.]+[،؟!:.]*", saying) if part.split() for w in cut_long(part.split())]
    merged: list[str] = []
    for line in out:
        both = len(line.split()) + (len(merged[-1].split()) if merged else 99)
        if both <= 7 or (len(line.split()) < 3 and both <= 11):
            merged[-1] += " " + line
        else:
            merged.append(line)
    return merged


STYLE = """أمثلة على الأسلوب المطلوب (من أحاديث أخرى، لا تنسخها):
- opening: «يَتِيمٌ… يَنْتَظِرُ يَدًا حَانِيَةً.» / «مُؤْمِنٌ… لَا يَخْسَرُ أَبَدًا.» / «قَبْلَ أَنْ تَنَامَ… أَرْبَعُ سُنَنٍ تَحْفَظُ بَيْتَكَ.»
- reflection: «فِي النِّعْمَةِ شُكْرٌ… وَفِي الْبَلَاءِ صَبْرٌ.» / «أَشْيَاءُ صَغِيرَةٌ… تَبْنِي أُخُوَّةً كَبِيرَةً.»
- reminder: «فَكُنْ لِأَخِيكَ… سَنَدًا.» / «فَفَرِّجْ عَنْ غَيْرِكَ… يُفَرِّجِ اللَّهُ عَنْكَ.»
- hook: «المؤمنُ للمؤمنِ كالبنيان» / «ثلاثةُ أعمالٍ لا تنقطع بعد الموت»"""


def choose(options: list[dict]) -> int:
    listing = "\n".join(f"{i}. {o['arabic']}\n   ({o['english'][-260:]})" for i, o in enumerate(options))
    ans = llm.ask(
        "أنت تختار حديثًا واحدًا لفيديو قصير (٣٠ ثانية) لعامة المسلمين من كل الأعمار. اختر الحديث الأوضح معنى بنفسه دون شرح، "
        "الذي فيه أمل أو خُلُق أو ذكر أو عمل صالح يسهل فعله اليوم. لا تختر حديثًا ناقص المعنى أو يحتاج سياقًا أو فيه حكم فقهي مختلف فيه.\n\n"
        f"{listing}\n\nأعد رقم الحديث الأفضل، أو -1 إن لم يصلح أي منها.",
        llm.obj(best={"type": "integer", "minimum": -1, "maximum": len(options) - 1}), temperature=0.2)
    return int(ans["best"])


def write(h: dict, lines: list[str], scenes: list[str], note: str = "") -> dict:
    numbered = "\n".join(f"{i + 1}. {x}" for i, x in enumerate(lines))
    art = "\n".join(f"- {s}: {SCENES[s]}" for s in scenes)
    return llm.ask(
        f"أنت كاتب محتوى إسلامي بليغ بالعربية الفصحى. هذا حديث صحيح ({SOURCE[h['book']][1]} {h['number']}):\n«{h['arabic']}»\n"
        f"ترجمته: {h['english']}\n\nاكتب الجمل القصيرة التي تحيط بالحديث في فيديو مسموع.\n{STYLE}\n\n"
        "القواعد:\n- opening و reflection و reminder: جملة واحدة لكل منها، من 3 إلى 9 كلمات، بالتشكيل الكامل لكل كلمة، نحو سليم.\n"
        "- المعنى مأخوذ من هذا الحديث فقط: لا وعد بثواب غير مذكور، لا حكم جديد، لا آية، لا حديث آخر، لا تكرار لنص الحديث.\n"
        "- hook: عنوان جذاب صادق من 3 إلى 7 كلمات.\n- lesson: جملة عملية قصيرة للمنشور من 4 إلى 12 كلمة بلا تشكيل كامل.\n"
        "- opening_en, reflection_en, reminder_en: ترجمة إنجليزية طبيعية لكل جملة.\n"
        f"- lines_en: ترجمة إنجليزية لكل سطر من أسطر الحديث بالترتيب، عددها {len(lines)}:\n{numbered}\n"
        "- keywords: من 2 إلى 4 كلمات مهمة منسوخة كما هي من نص الحديث.\n"
        f"- scene: أنسب مشهد من هذه القائمة:\n{art}\n{note}",
        llm.obj(hook=llm.TEXT, opening=llm.TEXT, reflection=llm.TEXT, reminder=llm.TEXT, opening_en=llm.TEXT,
                reflection_en=llm.TEXT, reminder_en=llm.TEXT, lines_en=llm.texts(len(lines)), lesson=llm.TEXT,
                keywords={"type": "array", "items": llm.TEXT, "minItems": 1, "maxItems": 4}, scene=llm.one_of(*scenes)))


def faults(h: dict, t: dict, n_lines: int) -> list[str]:
    """What a program can check for certain."""
    bad = []
    for key, low, high in (("opening", 3, 10), ("reflection", 3, 11), ("reminder", 2, 10), ("hook", 2, 8), ("lesson", 3, 14)):
        text = t[key].strip()
        n = len(plain(text).split())
        if not low <= n <= high:
            bad.append(f"{key} has {n} words")
        if re.search(r"[A-Za-z0-9\u0660-\u0669#«»\"{}\[\]]", text):
            bad.append(f"{key} has characters that do not belong")
        if re.search(r"قال (?:رسول|النبي|الله|تعالى)|رواه|حديث", plain(text)):
            bad.append(f"{key} quotes something")
        if "عشق" in plain(text):   # not a word for Allah or the Prophet; videos can be approved without the owner now
            bad.append(f"{key} uses the word عشق")
        if key in ("opening", "reflection", "reminder"):
            letters = len(re.findall(r"[\u0621-\u064a]", text))
            if len(re.findall(r"[\u064b-\u0652]", text)) < letters * 0.45:
                bad.append(f"{key} is missing vowel marks")
            if len(grams(text, 3) & grams(h["arabic"], 3)) > 1:
                bad.append(f"{key} repeats the hadith")
    for key in ("opening_en", "reflection_en", "reminder_en"):
        if re.search(r"[\u0600-\u06ff]", t[key]) or not 2 <= len(t[key].split()) <= 20:
            bad.append(f"{key} is not a short English sentence")
    if len(t["lines_en"]) != n_lines or any(re.search(r"[\u0600-\u06ff]", x.replace("ﷺ", "")) or len(x) < 3 for x in t["lines_en"]):
        bad.append("lines_en does not match the lines")
    return bad


def marks_of(word: str) -> str:
    """The vowelling of a word without its last letter's vowel and without optional marks (sukun, the vowel before a long letter)."""
    word = re.sub(r"[^\u0621-\u064a\u064b-\u0652\u0670]", "", word).replace("\u0652", "").replace("\u0670", "")
    word = re.sub(r"([\u064b-\u0650])\u0651", "\u0651\\1", word)              # shadda first, then its vowel
    word = re.sub(r"^ا?ل(?=[\u0621-\u064a])", "ال", word)
    word = re.sub(r"\u064e(?=ا)|\u0650(?=ي(?![\u064b-\u0651]))|\u064f(?=و(?![\u064b-\u0651]))|(?<=[اآ])[\u064b-\u0650]", "", word)
    word = re.sub(r"(?<=ال)([تثدذرزسشصضطظلن])\u0651", r"\1", word)              # sun letters: the shadda is optional
    return re.sub(r"[\u064b-\u0650]+$", "", word)


def fix_vowels(sentence: str) -> str | None:
    """The voice reads the vowel marks as written, so every word needs two votes out of three:
    the writer's own and two fresh ones given to the bare sentence. None if a word stays unclear."""
    bare = MARKS.sub("", sentence)
    votes = [sentence]
    for heat in (0.0, 0.4):
        got = llm.ask(f"شكّل هذه الجملة تشكيلًا كاملًا صحيحًا نحوًا وصرفًا، دون تغيير أي حرف أو علامة ترقيم أو إضافة كلمة:\n{bare}",
                      llm.obj(sentence=llm.TEXT), temperature=heat)["sentence"].strip()
        if plain(got).split() == plain(bare).split() and len(got.split()) == len(sentence.split()):
            votes.append(got)
    if len(votes) < 2:
        return None
    out = []
    for words in zip(*(v.split() for v in votes)):
        keys = [marks_of(w) for w in words]
        best = max(keys, key=keys.count)
        if keys.count(best) < 2 or keys[0] != best:  # the writer meant another word: write a simpler sentence instead
            return None
        chosen = [w for w, k in zip(words, keys) if k == best]
        out.append(max(chosen, key=lambda w: (chosen.count(w), len(w))))   # also settles the last vowel
    return " ".join(out)


def say_again(h: dict, key: str, sentence: str) -> dict:
    """One sentence in simpler words, when its vowels were not certain."""
    task = {"opening": "افتتاح يشد السامع قبل الحديث", "reflection": "تأمل في معنى الحديث", "reminder": "تذكير عملي في الختام"}[key]
    return llm.ask(
        f"حديث صحيح: «{h['arabic']}»\n\nهذه الجملة ({task}) في فيديو مسموع: {sentence}\n"
        "أعد صياغتها بكلمات أبسط وأشهر لا يختلف أحد في تشكيلها، من 3 إلى 8 كلمات، بالتشكيل الكامل، بأسلوب بليغ، "
        "بلا وعد أو حكم غير مذكور في الحديث وبلا تكرار لنصه. وأعد ترجمتها الإنجليزية.",
        llm.obj(sentence=llm.TEXT, english=llm.TEXT), temperature=0.8)


def settle_vowels(h: dict, t: dict, key: str, n_lines: int) -> bool:
    """Make sure every vowel of this sentence is certain; False if four wordings were all doubtful."""
    for attempt in range(4):
        fixed = fix_vowels(t[key]) if not faults(h, t, n_lines) else None
        if fixed is not None:
            t[key] = fixed
            return True
        if attempt < 3:
            new = say_again(h, key, t[key])
            print(f"  {key} again: {new['sentence']}", flush=True)
            t[key], t[f"{key}_en"] = dots(new["sentence"]), new["english"].strip()
    return False


def dots(text: str) -> str:
    return re.sub(r"\s*(?:\.{2,}|…)\s*", "… ", text).strip()


def review(h: dict, lines: list[str], t: dict) -> dict:
    pairs = "\n".join(f"{a}  =  {b}" for a, b in zip(lines, t["lines_en"]))
    return llm.ask(
        "أنت مدقق لغوي وشرعي صارم. راجع نص فيديو كتبه شخص آخر حول حديث صحيح.\n"
        f"الحديث: «{h['arabic']}»\nالترجمة المعتمدة: {h['english']}\n\n"
        f"العنوان: {t['hook']}\nالافتتاح: {t['opening']} ({t['opening_en']})\nالتأمل: {t['reflection']} ({t['reflection_en']})\n"
        f"التذكير: {t['reminder']} ({t['reminder_en']})\nدرس المنشور: {t['lesson']}\nترجمة الأسطر:\n{pairs}\n\n"
        "language_ok: هل العربية سليمة نحوًا وإملاءً وتشكيلًا؟\n"
        "faithful: هل كل جملة موافقة لمعنى الحديث، بلا وعد أو حكم أو معلومة ليست فيه؟\n"
        "english_ok: هل الترجمة صحيحة؟\nproblem: إن وُجد خطأ فاذكره باختصار، وإلا فاكتب «لا شيء».",
        llm.obj(problem={"type": "string", "maxLength": 240}, language_ok=llm.BOOL, faithful=llm.BOOL, english_ok=llm.BOOL), temperature=0.1)


def save(h: dict, lines: list[str], t: dict) -> str:
    name = f"{h['book'][0]}{h['number']}"
    short, ar, en = SOURCE[h["book"]]
    clean = lambda s: re.sub(r"\s*(\.{3}|…)\s*", "… ", s.strip()).strip()  # noqa: E731
    stop = lambda s: s if re.search(r"[.؟!…]$", s) else s + "."  # noqa: E731
    opening, reflection, reminder = (stop(clean(t[k])) for k in ("opening", "reflection", "reminder"))
    said = [x if i < len(lines) - 1 else stop(x) for i, x in enumerate(lines)]
    script = [f"[warm, heartfelt, calm] {opening}", "قَالَ رَسُولُ اللَّهِ صَلَّى اللَّهُ عَلَيْهِ وَسَلَّمَ:", *said,
              f"[softly] {reflection}", f"[warmly] {reminder}"]
    in_hadith = set(plain(h["arabic"]).split())
    accent = [MARKS.sub("", w).strip("،.:؟! ") for k in t["keywords"] for w in k.split() if plain(w) in in_hadith and len(plain(w)) > 2]
    hook = clean(t["hook"]).strip(" .")
    label = lambda x, e: {"label": x, "en": e.strip().strip('"“”')}  # noqa: E731
    meta = {
        "hook": hook, "hookAccent": [MARKS.sub("", max(hook.split(), key=lambda w: (plain(w) in in_hadith, len(plain(w)))))],
        "short": f"رواه {short}", "sourceAr": f"{ar} {arabic_digits(h['number'])}", "sourceEn": f"{en} {h['number']}",
        "scene": f"hadith-{t['scene']}-h1.mp4", "accent": accent[:6],
        "lines": [label("تأمّل", t["opening_en"]), {"label": f"عن {h['narrator']}"},
                  *[label("الحديث", e) for e in t["lines_en"]],
                  label("تأمّل", t["reflection_en"]), label("تذكير", t["reminder_en"])],
        "caption": (f"{MARKS.sub('', opening).rstrip('.')} 🤍 حديث صحيح\n\nقال رسول الله ﷺ:\n«{h['arabic']}»\n"
                    f"📚 رواه {short} ({arabic_digits(h['number'])})\n\n{clean(t['lesson']).rstrip('.')} 🤍\n\n"
                    "أرسلها لمن تحب، فمن دلّ على خير فله مثل أجر فاعله 🤍\n\n#حديث_صحيح #سنة_نبوية #Haditho_97"),
        "madeBy": "auto", "arabic": h["arabic"],
    }
    SCRIPTS.mkdir(parents=True, exist_ok=True)
    (SCRIPTS / f"{name}.txt").write_text("\n".join(script) + "\n", encoding="utf-8")
    (META / f"{name}.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return name


def recent_scenes() -> list[str]:
    """Scenes of the newest videos, so neighbours do not look the same."""
    names = [re.sub(r"^hadith-|-[hv]\d+\.mp4$", "", e["file"])
             for e in json.loads((ROOT / "hadith" / "schedule.json").read_text(encoding="utf-8"))["videos"]]
    names += [re.sub(r"^hadith-|-[hv]\d+$", "", p.stem) for p in (ROOT / "hadith" / "drafts").glob("*.mp4")]
    out = []
    for n in names[-6:]:
        meta = META / f"{n}.json"
        scene = json.loads(meta.read_text(encoding="utf-8"))["scene"] if meta.exists() else f"hadith-{n}-h1.mp4"
        out.append(re.sub(r"^hadith-|-h1\.mp4$", "", scene))
    return out


def refusals(reason: str) -> list[dict]:
    """What the owner refused for this reason on the phone page (refusals.json), newest last."""
    path = ROOT / "refusals.json"
    said = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    return [r for r in said if r["account"] == "hadith" and r["reason"] == reason]


def unwanted_texts() -> str:
    """For the writer: the sentences around the last refused hadiths, so new ones do not sound like them."""
    out = []
    for r in refusals("words")[-5:]:
        path = SCRIPTS / f"{re.sub(r'^hadith-|-[hv][0-9]+[.]mp4$', '', r['file'])}.txt"
        if path.exists():
            said = [re.sub(r"\[.*?\]\s*", "", x).strip() for x in path.read_text(encoding="utf-8").splitlines() if x.startswith("[")]
            out.append("- " + " / ".join(said))
    return "رفض صاحب الحساب نصوص هذه الفيديوهات، فاكتب بأسلوب مختلف عنها ولا تكرر عباراتها:\n" + "\n".join(out) + "\n" if out else ""


def ideas(count: int) -> list[str]:
    seen = used_grams()
    options = [h for h in pool() if is_new(h["arabic"], seen)]
    have = {p.stem for p in META.glob("*.json")}
    options = [h for h in options if f"{h['book'][0]}{h['number']}" not in have]
    random.shuffle(options)
    print(f"{len(options)} short sahih hadiths not used yet", flush=True)
    have_scene = [s for s in SCENES if (ROOT / "hadith" / "videos" / f"hadith-{s}-h1.mp4").exists()]
    disliked = {re.sub(r"^hadith-|-h1\.mp4$", "", r.get("scene", "")) for r in refusals("picture")}
    have_scene = [s for s in have_scene if s not in disliked] or have_scene
    avoid = unwanted_texts()
    made, scenes_used, rounds = [], recent_scenes(), 0
    while len(made) < count and len(options) >= 8 and rounds < count * 4 + 4:
        rounds += 1
        batch, options = options[:8], options[8:]
        try:
            pick = choose(batch)
        except RuntimeError as exc:
            print(f"  choosing: {exc}", flush=True)
            continue
        if pick < 0:
            continue
        h = batch[pick]
        if not is_new(h["arabic"], seen):  # the same saying can appear in both books
            continue
        lines = split_lines(h["arabic"])
        free = [s for s in have_scene if s not in scenes_used[-6:]] or have_scene
        note = ""
        for attempt in range(3):
            try:
                t = write(h, lines, free, avoid + note)
                for key in ("opening", "reflection", "reminder", "hook", "lesson"):
                    t[key] = dots(t[key])
                bad = faults(h, t, len(lines))
                for key in ("opening", "reflection", "reminder") if not bad else ():
                    if not settle_vowels(h, t, key, len(lines)):
                        bad.append(f"تشكيل هذه الجملة غير مؤكد، أعد صياغتها بكلمات أبسط: {t[key]}")
                        break
                verdict = review(h, lines, t) if not bad else None
            except RuntimeError as exc:  # the model gave no usable answer: take the next hadith
                print(f"  {h['book']} {h['number']}: {exc}", flush=True)
                break
            if not bad:
                if verdict["language_ok"] and verdict["faithful"] and verdict["english_ok"]:
                    name = save(h, lines, t)
                    made.append(name)
                    seen |= grams(h["arabic"])
                    scenes_used.append(t["scene"])
                    print(f"new: {name} · {t['hook']}", flush=True)
                    break
                bad = [verdict["problem"]]
            print(f"  {h['book']} {h['number']} try {attempt + 1}: {'; '.join(bad)[:200]}", flush=True)
            note = "صحّح هذه الملاحظات من المحاولة السابقة: " + "؛ ".join(bad)
    print(f"ideas ready: {len(made)} of {count}", flush=True)
    return made


def unfinished() -> list[str]:
    """Entries with text but no video, oldest first (left over when an earlier run stopped half way)."""
    made = {re.sub(r"^hadith-|-[hv]\d+$", "", p.stem) for d in ("videos", "drafts") for p in (ROOT / "hadith" / d).glob("*.mp4")}
    refused = set(json.loads(REJECTED.read_text(encoding="utf-8"))) if REJECTED.exists() else set()
    refused |= set(json.loads(HELD.read_text(encoding="utf-8"))) if HELD.exists() else set()
    return sorted(p.stem for p in META.glob("*.json")
                  if p.stem not in made | refused and (SCRIPTS / f"{p.stem}.txt").exists())


def without_voice() -> list[str]:
    return [n for n in unfinished() if not (VOICES / f"{n}.mp3").exists()]


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if sys.argv[1:2] == ["ideas"]:
        want = int(sys.argv[2])
        if want > 0 and not ideas(want):
            sys.exit("::error::No new hadith passed the checks this time. Try again.")
    elif sys.argv[1:2] == ["ready"]:
        print(len(unfinished()))
    else:
        sys.exit(__doc__)
