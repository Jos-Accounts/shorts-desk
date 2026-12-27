import hadith as h

H = {"book": "muslim", "number": 2626, "arabic": "لَا تَحْقِرَنَّ مِنَ الْمَعْرُوفِ شَيْئًا وَلَوْ أَنْ تَلْقَى أَخَاكَ بِوَجْهٍ طَلْقٍ", "english": "x"}
GOOD = {"hook": "ابتسامتك معروف", "opening": "عارف إن ابتسامتك في وش أخوك حاجة كبيرة؟", "reflection": "يعني حاجة بسيطة خالص، ومحسوبة لك.", "reminder": "فابتسم لأول حد تقابله النهارده.",
        "opening_en": "A smiling face opens hearts.", "reflection_en": "A small kindness with a big effect.", "reminder_en": "So smile at your brother today.",
        "lines_en": ["Do not belittle any good deed,", "even meeting your brother with a cheerful face."], "lesson": "ابدأ يومك بابتسامة صادقة"}

for text in (H["arabic"], "إِيَّاكُمْ وَالظَّنَّ، فَإِنَّ الظَّنَّ أَكْذَبُ الْحَدِيثِ، وَلَا تَحَسَّسُوا، وَلَا تَجَسَّسُوا، وَكُونُوا عِبَادَ اللَّهِ إِخْوَانًا", "كَلِمَةٌ"):
    lines = h.split_lines(text)
    assert " ".join(lines) == text and all(len(x.split()) <= 12 for x in lines), lines
assert h.plain(h.tidy("لاَ إِلَهَ إِلاَّ اللَّهُ شَىْءٌ")) == h.plain("لاَ إِلَهَ إِلاَّ اللَّهُ شَىْءٌ") and h.tidy("لاَ شَىْءٌ") == "لَا شَيْءٌ"

assert h.narrator("حدثنا جرير عن الأعمش عن أبي صالح عن أبي هريرة قال قال رسول الله صلى الله عليه وسلم").startswith("أبي هريرة")
assert h.narrator("حدثنا جرير عن منصور عن أبي وائل عن فلان قال قال رسول الله صلى الله عليه وسلم") is None
assert h.narrator("عن سماك عن جابر بن سمرة قال قال رسول الله صلى الله عليه وسلم") is None

assert h.faults(H, GOOD, 2) == [], h.faults(H, GOOD, 2)
for key, value in {"opening": "وَجْهٌ بَاسِمٌ يَفْتَحُ الْقُلُوبَ", "reminder": "النبي قال رسول الله ابتسموا", "hook": "Smile معنا اليوم", "reflection": "لَا تَحْقِرَنَّ مِنَ الْمَعْرُوفِ شَيْئًا أَبَدًا",
                   "opening_en": "وجه", "lines_en": ["one"]}.items():
    assert h.faults(H, {**GOOD, key: value}, 2), key
assert h.faults(H, {**GOOD, "opening": "هل تعرف أن هذا معروف كبير؟"}, 2)
assert h.faults(H, {**GOOD, "opening": "وجه باسم يفتح القلوب", "reflection": "معروف صغير أثره كبير", "reminder": "ابتسم لأخيك اليوم"}, 2)
assert not h.is_new(H["arabic"], h.grams(H["arabic"])) and h.is_new(H["arabic"], h.grams("كلام آخر لا علاقة له بهذا الحديث"))
print("hadith rules: all checks passed")
import heard  # noqa: E402
assert heard.differences("[gentle] عَجَبًا لِأَمْرِ الْمُؤْمِنِ", "عجبا لأمر المؤمن") == []
assert heard.differences("عجبا لأمر المؤمن إن أمره كله خير", "عجبا لأمر المؤمن عجبا لأمر المؤمن إن أمره كله خير")
assert heard.differences("عجبا لأمر المؤمن إن أمره كله خير", "عجبا لأمر المؤمن")
print("listening rules: all checks passed")
