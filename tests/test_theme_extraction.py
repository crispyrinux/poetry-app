from services.theme_extraction_service.app.themes import extract_themes


def test_extracts_relevant_themes_and_limits_results():
    result = extract_themes(
        "Hujan dan Kenangan",
        "Di bawah langit senja aku mengenang seseorang yang telah pergi.",
        limit=2,
    )

    names = [item["theme"] for item in result]
    assert len(result) <= 2
    assert "alam" in names
    assert "kerinduan" in names


def test_returns_empty_for_text_without_dictionary_terms():
    result = extract_themes("Sebuah Puisi", "kata asing yang tidak ada dalam kamus tema")
    assert result == []
