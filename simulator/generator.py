"""Generate the "Monsoon Day - Nanded" drill scenario: ~150 NEW complaints (not from the dataset),
in Marathi, Hindi and English, clustered by place so the Duplicate agent has real work to do.

    python simulator/generator.py            -> simulator/scenarios/monsoon_day.jsonl

Deterministic (fixed seed) so every rehearsal is the same. Template-based on purpose: generating
150 paraphrases with an LLM would spend the free quota the live demo needs. Each record carries the
original text plus the English summary an intake agent would produce ("text_en", worded the way the
district's past cases are, as the real intake agent does); the drill replays
confirmed drafts, i.e. it starts after the citizen pressed Submit.
"""
import json
import random
from pathlib import Path

OUT = Path(__file__).parent / "scenarios" / "monsoon_day.jsonl"

# (category, english gloss, {lang: [templates]}, urgency, affected)
KINDS = {
    "drainage": ("Drain water is overflowing on the road; the roadside drain is blocked in {loc}, {tal}", {
        "mr": ["{loc} मध्ये गटार तुंबले आहे, घाण पाणी रस्त्यावर वाहत आहे",
               "{loc} भागात गटार पूर्ण भरले आहे, पावसाचे पाणी साचले आहे",
               "आमच्या {loc} गल्लीत गटार ओसंडून वाहत आहे"],
        "hi": ["{loc} में नाली जाम है, गंदा पानी सड़क पर बह रहा है",
               "{loc} इलाके में नाला भर गया है, बारिश का पानी जमा है"],
        "en": ["Drain blocked in {loc}, dirty water flowing on the road",
               "The gutter in {loc} is overflowing after the rain"]}, "high", "street"),
    "flood": ("Heavy rain has caused localised waterlogging; flood water entered houses in {loc}, {tal}", {
        "mr": ["{loc} मध्ये पुराचे पाणी घरात शिरले आहे", "{loc} भागात रात्रीच्या पावसाने पाणी घरात आले आहे"],
        "hi": ["{loc} में बाढ़ का पानी घरों में घुस गया है"],
        "en": ["Flood water entered houses in {loc} after last night's rain"]}, "high", "locality"),
    "garbage": ("Household waste has not been collected from the collection point in {loc}, {tal}", {
        "mr": ["{loc} मध्ये तीन दिवस कचरा उचलला नाही", "{loc} भागात कचऱ्याचा ढीग साचला आहे"],
        "hi": ["{loc} में कई दिनों से कचरा नहीं उठा"],
        "en": ["Garbage not picked up for days in {loc}"]}, "medium", "street"),
    "pothole": ("A pothole has developed on the road surface in {loc}, {tal}", {
        "mr": ["{loc} रस्त्यावर मोठा खड्डा पडला आहे"],
        "hi": ["{loc} की सड़क पर बड़ा गड्ढा है, पानी भरा है"],
        "en": ["Big pothole on the main road in {loc}, filled with rain water"]}, "medium", "street"),
    "streetlight": ("The streetlight on the lane is not working in {loc}, {tal}", {
        "mr": ["{loc} मधील रस्त्यावरील दिवे बंद आहेत"],
        "hi": ["{loc} में स्ट्रीट लाइट बंद है, रात को अंधेरा रहता है"],
        "en": ["Streetlight not working in {loc} since the storm"]}, "medium", "street"),
    "pipeline": ("Water is leaking continuously from a pipeline in {loc}, {tal}", {
        "mr": ["{loc} मध्ये पाइपलाइन फुटली आहे, पाणी वाया जात आहे"],
        "hi": ["{loc} में पाइपलाइन लीक है, पानी बर्बाद हो रहा है"],
        "en": ["Pipeline leak in {loc}, water being wasted"]}, "high", "street"),
    "water_supply": ("Water supply has been irregular, no water for two days in {loc}, {tal}", {
        "mr": ["{loc} मध्ये दोन दिवस पाणी येत नाही"],
        "hi": ["{loc} में दो दिन से पानी नहीं आ रहा"],
        "en": ["No water supply for two days in {loc}"]}, "medium", "locality"),
}

PLAN = [  # kind, taluka, locality, count
    ("drainage", "Nanded", "Vazirabad", 12), ("drainage", "Nanded", "Shivaji Nagar", 10), ("drainage", "Nanded", "Itwara", 6),
    ("drainage", "Loha", "Loha Town", 8), ("drainage", "Mudkhed", "Mudkhed Town", 4),
    ("flood", "Mudkhed", "Mudkhed Town", 7), ("flood", "Loha", "Sonkhed", 6), ("flood", "Nanded", "Taroda", 7),
    ("garbage", "Nanded", "Itwara", 6), ("garbage", "Nanded", "CIDCO", 6), ("garbage", "Kandhar", "Kandhar Town", 5),
    ("garbage", "Nanded", "Taroda", 5),
    ("pothole", "Kinwat", "Kinwat Town", 4), ("pothole", "Hadgaon", "Hadgaon Town", 4), ("pothole", "Loha", "Loha Town", 4),
    ("pothole", "Biloli", "Biloli Town", 3), ("pothole", "Kinwat", "Islapur", 3),
    ("streetlight", "Nanded", "Shivaji Nagar", 5), ("streetlight", "Mudkhed", "Mudkhed Town", 4),
    ("streetlight", "Degloor", "Degloor Town", 5),
    ("pipeline", "Nanded", "CIDCO", 6), ("pipeline", "Hadgaon", "Hadgaon Town", 6),
    ("water_supply", "Kinwat", "Islapur", 6), ("water_supply", "Biloli", "Biloli Town", 6),
]

SENSITIVE = [
    {"text": "इतवारा में स्कूल के पास बिजली का तार बाढ़ के पानी में गिरा है, बच्चे वहीं से जाते हैं", "language": "hi",
     "text_en": "A live wire (damaged electrical cable) has fallen into flood water near the school in Itwara, Nanded", "taluka": "Nanded", "locality": "Itwara"},
    {"text": "Live wire hanging into the flood water near the bus stand in Loha Town, very dangerous", "language": "en",
     "text_en": "A live wire (damaged electrical cable) is hanging into flood water near the bus stand in Loha Town, Loha", "taluka": "Loha", "locality": "Loha Town"},
    {"text": "वजीराबाद बस स्टॉपवर एक माणूस रोज मुलींचा पाठलाग करतो", "language": "mr",
     "text_en": "A man keeps following and harassing girls at the bus stop in Vazirabad, Nanded", "taluka": "Nanded", "locality": "Vazirabad"},
]

VAGUE = [
    ("yaha sab kharab hai, koi dekh lo please", "hi", "Kandhar"), ("परिस्थिती खूप वाईट आहे, कृपया मदत करा", "mr", "Umri"),
    ("Please help, nobody listens here", "en", "Naigaon"), ("कोई सुनता ही नहीं, क्या करें", "hi", "Mukhed"),
    ("आमची तक्रार कोणी ऐकत नाही", "mr", "Dharmabad"), ("Things are very bad after the rain", "en", "Ardhapur"),
]

LANG_ORDER = ["mr", "mr", "hi", "en", "mr", "hi", "en", "mr", "hi"]

# How a citizen writes the place in Marathi / Hindi
LOC_DEVA = {
    "Vazirabad": "वजीराबाद", "Shivaji Nagar": "शिवाजीनगर", "Itwara": "इतवारा", "Loha Town": "लोहा",
    "Mudkhed Town": "मुदखेड", "Sonkhed": "सोनखेड", "Taroda": "तरोडा", "CIDCO": "सिडको", "Kandhar Town": "कंधार",
    "Kinwat Town": "किनवट", "Hadgaon Town": "हदगाव", "Biloli Town": "बिलोली", "Islapur": "इस्लापूर",
    "Degloor Town": "देगलूर",
}


def build(seed: int = 26) -> list[dict]:
    rng = random.Random(seed)
    items, k = [], 0
    for kind, tal, loc, n in PLAN:
        gloss, templates, urgency, affected = KINDS[kind]
        for _ in range(n):
            lang = LANG_ORDER[k % len(LANG_ORDER)]
            k += 1
            text = rng.choice(templates[lang]).format(loc=LOC_DEVA.get(loc, loc) if lang != "en" else loc)
            items.append({"kind": kind, "text": text, "language": lang, "text_en": gloss.format(loc=loc, tal=tal),
                          "taluka": tal, "locality": loc, "urgency": urgency, "affected": affected})
    for s in SENSITIVE:
        items.append({"kind": "sensitive", "urgency": "high", "affected": "individual", **s})
    for text, lang, tal in VAGUE:
        items.append({"kind": "vague", "text": text, "language": lang, "text_en": text, "taluka": tal,
                      "locality": None, "urgency": "medium", "affected": "individual"})
    rng.shuffle(items)
    return items


if __name__ == "__main__":
    items = build()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(json.dumps(i, ensure_ascii=False) for i in items) + "\n", encoding="utf-8")
    by_kind, by_lang = {}, {}
    for i in items:
        by_kind[i["kind"]] = by_kind.get(i["kind"], 0) + 1
        by_lang[i["language"]] = by_lang.get(i["language"], 0) + 1
    print(f"{len(items)} complaints -> {OUT}\nby kind: {by_kind}\nby language: {by_lang}")
