import pytest
from sqlalchemy import select

from backend import schemas
from backend.models import ApiUsageLog, TranslationCache
from backend.services import gemini_client


@pytest.fixture
def translator(gemini):
    gemini.answers[schemas.LLMTranslations] = lambda contents: schemas.LLMTranslations(items=[
        {"id": i, "source_language": "hi", "english": f"english {i}"}
        for i in range(contents.count("\n["))
    ])
    return gemini


def test_second_translation_uses_the_cache(translator, db):
    first = gemini_client.translate_to_english(["नमस्ते दुनिया", "धन्यवाद"])
    assert translator.count("translate") == 1
    second = gemini_client.translate_to_english(["नमस्ते   दुनिया"])  # only spacing differs
    assert translator.count("translate") == 1
    assert second["नमस्ते   दुनिया"].english == first["नमस्ते दुनिया"].english
    rows = db.scalars(select(TranslationCache)).all()
    assert len(rows) == 2 and all(len(r.text_hash) == 64 for r in rows)
    gemini_client.flush_usage()
    assert db.scalar(select(ApiUsageLog).where(ApiUsageLog.cache_hit.is_(True)))


def test_only_missing_texts_are_sent(translator, client):
    gemini_client.translate_to_english(["एक"])
    gemini_client.translate_to_english(["एक", "दो"])
    assert "दो" in translator.calls[-1][1] and "एक" not in translator.calls[-1][1]


def test_incomplete_translation_is_an_error_and_not_cached(gemini, db):
    gemini.answers[schemas.LLMTranslations] = schemas.LLMTranslations(items=[])
    with pytest.raises(gemini_client.GeminiError):
        gemini_client.translate_to_english(["नमस्ते"])
    assert db.scalar(select(TranslationCache)) is None


@pytest.mark.parametrize(("text", "expected"), [
    ("Why was this marked outdated?", True), ("Show contradicting sources", True),
    ("यह वीडियो कब का है?", False), ("yeh video kab ka hai bhai", False),
    ("¿Por qué es falso este video?", False), ("2024", True),
])
def test_looks_english(text, expected):
    assert gemini_client.looks_english(text) is expected
