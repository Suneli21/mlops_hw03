from nimbusdesk.rag.chunking import split_text


def test_empty_text():
    assert split_text("") == []
    assert split_text("   ") == []


def test_short_text_is_one_chunk():
    assert split_text("Короткий текст") == ["Короткий текст"]


def test_long_text_is_split():
    text = " ".join(["слово"] * 500)
    chunks = split_text(text, max_chars=200, overlap_chars=30)

    assert len(chunks) > 1
    assert all(0 < len(chunk) <= 200 for chunk in chunks)


def test_invalid_overlap():
    try:
        split_text("text", max_chars=100, overlap_chars=100)
    except ValueError:
        pass
    else:
        raise AssertionError("Expected ValueError")
