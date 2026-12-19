from datetime import date

import pytest

from backend.services import rag_engine, search_connectors, vector_store
from backend.services.rag_engine import Evidence, decide_verdict, parse_partial_date, summarise
from backend.services.search_connectors import SearchHit

TODAY = date(2026, 6, 15)


def ev(stance, host="www.reuters.com", published=None):
    return Evidence(SearchHit(f"https://{host}/a", "t", "x", "ddg", published), "x", stance=stance)


def decide(**overrides):
    values = dict(
        status="supported", llm_confidence=0.95, explanation="Because.", stated_date=None,
        evidence_date=None, time_sensitive=True, presented_as_current=True,
        evidence=[ev("SUPPORTS")], today=TODAY,
    )
    return decide_verdict(**{**values, **overrides})


@pytest.mark.parametrize(("overrides", "verdict"), [
    ({"evidence_date": "2026-06-10"}, "TRUE-CURRENT"),
    ({"evidence_date": "2026-06"}, "TRUE-CURRENT"),
    ({"evidence_date": "2019-07-10"}, "MISLEADING/OUTDATED"),
    ({"evidence_date": "2019", "presented_as_current": False}, "TRUE-HISTORICAL"),
    # The video claims a recent date, but the evidence dates the event to 2019.
    ({"stated_date": "2026-06-14", "evidence_date": "2019-07"}, "MISLEADING/OUTDATED"),
    ({"time_sensitive": False, "evidence_date": "1969-07-20"}, "TRUE-CURRENT"),
    ({"status": "refuted", "evidence": [ev("CONTRADICTS")]}, "FALSE"),
    ({"status": "distorted"}, "MISLEADING/OUTDATED"),
    ({"status": "insufficient"}, "UNVERIFIED"),
    # A verdict without a source that backs it is never accepted.
    ({"status": "refuted", "evidence": [ev("SUPPORTS")]}, "UNVERIFIED"),
    ({"evidence": []}, "UNVERIFIED"),
    ({"evidence": [ev("SUPPORTS", "www.reddit.com")]}, "UNVERIFIED"),
    ({"evidence": [ev("SUPPORTS", published=date(2021, 1, 1))]}, "MISLEADING/OUTDATED"),
    ({"evidence": [ev("SUPPORTS", published=date(2026, 6, 1))]}, "TRUE-CURRENT"),
])
def test_verdict_rules(overrides, verdict):
    assert decide(**overrides).verdict == verdict


def test_confidence_limits():
    single = decide(evidence_date="2026-06-10", evidence=[ev("SUPPORTS", "blog.example")])
    strong = decide(evidence_date="2026-06-10", evidence=[
        ev("SUPPORTS"), ev("SUPPORTS", "apnews.com"), ev("SUPPORTS", "bbc.com")])
    disputed = decide(evidence_date="2026-06-10", evidence=[
        ev("SUPPORTS"), ev("CONTRADICTS", "apnews.com")])
    assert single.confidence < 0.65 < strong.confidence
    assert disputed.confidence <= 0.6
    assert decide(status="insufficient").confidence == 0
    assert decide(evidence_date="2026-06-10", llm_confidence=7).confidence <= 1


def test_outdated_verdict_explains_the_date():
    decision = decide(evidence_date="2019-07")
    assert "2019-07" in decision.explanation and decision.event_date == date(2019, 7, 1)


@pytest.mark.parametrize(("text", "expected"), [
    ("2021", (date(2021, 1, 1), date(2021, 12, 31))),
    ("2024-02", (date(2024, 2, 1), date(2024, 2, 29))),
    ("2021-07-04", (date(2021, 7, 4), date(2021, 7, 4))),
    ("2021-13", None), ("last week", None), ("", None), (None, None),
])
def test_partial_dates(text, expected):
    assert parse_partial_date(text) == expected


@pytest.mark.parametrize(("verdicts", "overall"), [
    ([], "UNVERIFIED"), (["TRUE-CURRENT", "FALSE"], "FALSE"),
    (["TRUE-CURRENT", "MISLEADING/OUTDATED"], "MISLEADING/OUTDATED"),
    (["TRUE-CURRENT", "UNVERIFIED", "UNVERIFIED"], "UNVERIFIED"),
    (["TRUE-HISTORICAL", "TRUE-HISTORICAL", "TRUE-CURRENT"], "TRUE-HISTORICAL"),
])
def test_overall_verdict(verdicts, overall):
    assert summarise(verdicts)[0] == overall


def test_dual_query_searches_both_languages_and_survives_failures(monkeypatch, client):
    seen = []

    def connector(name, fail=False):
        def run(query):
            seen.append((name, query))
            if fail:
                raise RuntimeError("down")
            return [SearchHit("https://example.com/a#x", "T", f"<b>{query}</b>", name)]
        return run

    monkeypatch.setattr(search_connectors, "search_ddg_web", connector("ddg"))
    for name in ("search_ddg_news", "search_bluesky", "search_reddit"):
        monkeypatch.setattr(search_connectors, name, connector(name, fail=True))
    hits = search_connectors.dual_query_search("Delhi flood", "दिल्ली बाढ़")
    assert {q for n, q in seen if n == "ddg"} == {"Delhi flood", "दिल्ली बाढ़"}
    assert len(hits) == 1 and hits[0].url == "https://example.com/a"
    assert "<b>" not in hits[0].text
    seen.clear()
    search_connectors.dual_query_search("same", "Same")
    assert [q for n, q in seen if n == "ddg"] == ["same"]


def test_redirect_links_are_unwrapped():
    wrapped = ("https://rd.search.yahoo.com/_ylt=A/RV=2/RE=1/RO=10/"
               "RU=https%3a%2f%2fwww.bbc.com%2fnews%2f1/RK=2/RS=x-")
    assert search_connectors.direct_url(wrapped) == "https://www.bbc.com/news/1"
    assert search_connectors.direct_url("https://a.example/RU=x/") == "https://a.example/RU=x/"


def test_ranking_prefers_relevant_text_in_any_script():
    assert vector_store.lexical_score(["दिल्ली बाढ़"], "कल दिल्ली में बाढ़ आई।") == 1
    assert vector_store.lexical_score(["東京地震"], "昨日、東京で地震がありました") > 0.5
    assert vector_store.cosine([1, 0], [1, 0]) == 1 and vector_store.cosine([0, 0], [1, 0]) == 0
    items = [ev("NEUTRAL", "a.example"), ev("NEUTRAL", "b.example")]
    items[0].text, items[1].text = "cooking pasta", "Delhi flood report"
    assert rag_engine.rank_evidence(["Delhi flood"], None, items)[0] is items[1]


def test_chunking_keeps_decimals_and_size():
    assert rag_engine.chunk_text("Inflation was 3.14 percent. It fell.") == [
        "Inflation was 3.14 percent. It fell."]
    chunks = rag_engine.chunk_text("Short one. " + "x" * 2000 + ". End.")
    assert all(len(c) <= 900 for c in chunks) and sum(c.count("x") for c in chunks) == 2000


@pytest.mark.parametrize(("domain", "low", "high"), [
    ("factcheck.afp.com", 0.95, 1), ("pib.gov.in", 0.9, 1), ("old.reddit.com", 0, 0.2),
    ("notreuters.com", 0.5, 0.5), ("en.wikipedia.org", 0.75, 0.75),
])
def test_trust(domain, low, high):
    assert low <= search_connectors.trust_score(domain) <= high
