from __future__ import annotations

import re
import unicodedata
from collections import Counter

THEME_TERMS = {
    "kerinduan": {"rindu", "kenangan", "mengenang", "menunggu", "jauh", "pulang", "pergi", "hadir", "kembali", "bayang"},
    "alam": {"hujan", "langit", "senja", "laut", "gunung", "bunga", "angin", "pohon", "awan", "matahari", "bulan", "bintang", "sungai"},
    "perjuangan": {"juang", "perjuangan", "bangkit", "jatuh", "langkah", "luka", "mimpi", "berusaha", "bertahan", "menang"},
    "religi": {"tuhan", "doa", "sujud", "iman", "surga", "neraka", "ibadah", "takdir", "syukur", "ampun"},
    "sosial": {"rakyat", "negeri", "bangsa", "adil", "keadilan", "manusia", "miskin", "kota", "perang", "damai"},
    "kehilangan": {"kehilangan", "perpisahan", "pergi", "tiada", "kosong", "sepi", "sunyi", "nisan", "airmata", "tangis"},
    "kehidupan": {"hidup", "mati", "waktu", "usia", "jalan", "pilihan", "tumbuh", "dewasa", "hari", "esok"},
}


def extract_themes(title: str, content: str, limit: int = 2) -> list[dict]:
    text = unicodedata.normalize("NFKC", f"{title} {content}").lower()
    words = re.findall(r"[a-zA-ZÀ-ÿ]+", text)
    word_counts = Counter(words)
    results = []
    for theme, terms in THEME_TERMS.items():
        matched = sorted(term for term in terms if word_counts[term] > 0)
        score = sum(word_counts[term] for term in matched)
        if score:
            results.append({"theme": theme, "score": score, "matched_terms": matched})
    results.sort(key=lambda item: (-item["score"], item["theme"]))
    return results[:limit]
