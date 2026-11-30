from __future__ import annotations

import re
import unicodedata
from collections import Counter
from typing import Any

import stopwordsiso
import yake

STOPWORDS = set(stopwordsiso.stopwords("id")) | {
    "nya", "lah", "kah", "pun", "ku", "mu", "kau", "sang", "para",
    "sebuah", "seseorang", "sesuatu", "tersebut", "menjadi", "hingga",
}


def normalize_text(value: str) -> str:
    value = unicodedata.normalize("NFKC", value or "")
    value = re.sub(r"https?://\S+|www\.\S+", " ", value, flags=re.IGNORECASE)
    value = re.sub(r"<[^>]+>", " ", value)
    value = re.sub(r"[^\w\s'-]", " ", value, flags=re.UNICODE)
    return re.sub(r"\s+", " ", value).strip()


def _fallback_keywords(text: str, limit: int) -> list[dict[str, Any]]:
    words = [
        word.lower().strip("'-")
        for word in re.findall(r"[\w'-]+", text.lower(), flags=re.UNICODE)
        if len(word.strip("'-")) > 2 and word.lower() not in STOPWORDS and not word.isdigit()
    ]
    counts = Counter(words)
    return [
        {"keyword": word, "score": round(1 / count, 6), "rank": index}
        for index, (word, count) in enumerate(counts.most_common(limit), start=1)
    ]


def extract_keywords(title: str, content: str, limit: int = 5) -> list[dict[str, Any]]:
    """Extract a small list of candidate tags from one Indonesian poem.

    YAKE scores are ranking scores, not confidence percentages. Lower scores
    indicate candidates that YAKE considers more relevant.
    """
    clean_title = normalize_text(title)
    clean_content = normalize_text(content)
    text = f"{clean_title}. {clean_content}".strip(" .")

    if len(text) < 12:
        return []

    extractor = yake.KeywordExtractor(
        lan="id",
        stopwords=STOPWORDS,
        n=2,
        dedupLim=0.85,
        dedupFunc="seqm",
        windowsSize=1,
        top=max(limit * 3, limit),
    )
    candidates = extractor.extract_keywords(text)
    tags: list[dict[str, Any]] = []
    seen: set[str] = set()

    for phrase, score in candidates:
        keyword = re.sub(r"\s+", " ", phrase.strip().lower())
        tokens = re.findall(r"[\w'-]+", keyword, flags=re.UNICODE)
        if not keyword or keyword in seen or len(keyword) < 3:
            continue
        if not tokens or all(token in STOPWORDS for token in tokens):
            continue
        if all(token.isdigit() for token in tokens):
            continue
        seen.add(keyword)
        tags.append({"keyword": keyword, "score": round(float(score), 8), "rank": len(tags) + 1})
        if len(tags) >= limit:
            break

    if not tags:
        tags = _fallback_keywords(text, limit)

    return tags[:limit]
