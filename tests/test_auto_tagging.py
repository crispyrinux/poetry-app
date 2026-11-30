import pytest

yake = pytest.importorskip("yake")
pytest.importorskip("stopwordsiso")

from services.auto_tagging_service.app.extractor import extract_keywords


def test_extract_keywords_returns_ranked_tags():
    result = extract_keywords(
        "Hujan di Ujung Senja",
        "Di bawah langit senja aku menunggu hujan datang. "
        "Membawa kenangan yang tertinggal tentang rumah dan perjalanan.",
        limit=5,
    )

    assert 1 <= len(result) <= 5
    assert all(item["keyword"] for item in result)
    assert all(isinstance(item["score"], float) for item in result)
    assert [item["rank"] for item in result] == list(range(1, len(result) + 1))


def test_short_text_returns_no_tags():
    assert extract_keywords("Hai", "Hi", limit=5) == []
