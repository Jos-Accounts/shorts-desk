"""python maker/test_hadith.py   checks the rules in hadith.py, without network or model"""
import hadith as h

H = {"book": "muslim", "number": 2626, "arabic": "لَا تَحْقِرَنَّ مِنَ الْمَعْرُوفِ شَيْئًا وَلَوْ أَنْ تَلْقَى أَخَاكَ بِوَجْهٍ طَلْقٍ", "english": "x"}
GOOD = {"hook": "ابتسامتك معروف", "opening": "وَجْهٌ بَاسِمٌ… يَفْتَحُ الْقُلُوبَ.", "reflection": "مَعْرُوفٌ صَغِيرٌ… أَثَرُهُ كَبِيرٌ.", "reminder": "فَابْتَسِمْ لِأَخِيكَ… الْيَوْمَ.",
        "opening_en": "A smiling face opens hearts.", "reflection_en": "A small kindness with a big effect.", "reminder_en": "So smile at your brother today.",
        "lines_en": ["Do not belittle any good deed,", "even meeting your brother with a cheerful face."], "lesson": "ابدأ يومك بابتسامة صادقة"}

# the words of the hadith are never changed, only cut into lines
for text in (H["arabic"], "إِيَّاكُمْ وَالظَّنَّ، فَإِنَّ الظَّنَّ أَكْذَبُ الْحَدِيثِ، وَلَا تَحَسَّسُوا، وَلَا تَجَسَّسُوا، وَكُونُوا عِبَادَ اللَّهِ إِخْوَانًا", "كَلِمَةٌ"):
    lines = h.split_lines(text)
    assert " ".join(lines) == text and all(len(x.split()) <= 12 for x in lines), lines
assert h.plain(h.tidy("لاَ إِلَهَ إِلاَّ اللَّهُ شَىْءٌ")) == h.plain("لاَ إِلَهَ إِلاَّ اللَّهُ شَىْءٌ") and h.tidy("لاَ شَىْءٌ") == "لَا شَيْءٌ"

# only the last name of the chain is the narrator
assert h.narrator("حدثنا جرير عن الأعمش عن أبي صالح عن أبي هريرة قال قال رسول الله صلى الله عليه وسلم").startswith("أبي هريرة")
assert h.narrator("حدثنا جرير عن منصور عن أبي وائل عن فلان قال قال رسول الله صلى الله عليه وسلم") is None
assert h.narrator("عن سماك عن جابر بن سمرة قال قال رسول الله صلى الله عليه وسلم") is None

# faults: a clean text passes, each kind of mistake is caught
assert h.faults(H, GOOD, 2) == [], h.faults(H, GOOD, 2)
for key, value in {"opening": "وجه باسم يفتح القلوب", "reminder": "قَالَ رَسُولُ اللَّهِ تَبَسَّمُوا", "hook": "Smile معنا اليوم", "reflection": "لَا تَحْقِرَنَّ مِنَ الْمَعْرُوفِ شَيْئًا أَبَدًا",
                   "opening_en": "وجه", "lines_en": ["one"]}.items():
    assert h.faults(H, {**GOOD, key: value}, 2), key
assert not h.is_new(H["arabic"], h.grams(H["arabic"])) and h.is_new(H["arabic"], h.grams("كلام آخر لا علاقة له بهذا الحديث"))
# vowel votes: a real slip is outvoted, harmless spelling differences are not counted as slips
assert h.marks_of("بِسَّمَةٌ") != h.marks_of("بَسْمَةٌ") and h.marks_of("القُلُوبَ") == h.marks_of("الْقُلُوبِ") == h.marks_of("القُلُوْبُ")
assert h.marks_of("السَّلَامِ") == h.marks_of("السَلامِ") and h.marks_of("يَسِّرُوا") != h.marks_of("يُسِرُّوا") and h.marks_of("مُحَمَّد") == h.marks_of("مُحَمَّدٌ")
answers = iter(["بَسْمَةٌ وَسَلَامٌ… تَفْتَحُ الْقُلُوبَ.", "بَسْمَةٌ وَسَلَامٌ… تَفْتَحُ القُلُوبَ."])
h.llm.ask = lambda *a, **k: {"sentence": next(answers)}
assert h.fix_vowels("بِسَّمَةٌ وَسَلَامٌ… تَفْتَحُ الْقُلُوبَ.") is None  # doubtful: said again in simpler words
answers = iter(["كَتَبَ.", "كُتِبَ."])
assert h.fix_vowels("كُتُبٌ.") is None
print("hadith rules: all checks passed")
