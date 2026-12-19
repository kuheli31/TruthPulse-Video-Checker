import pytest

from backend import schemas
from backend.services import chatbot
from backend.services.chatbot import SourceRef, enforce_grounding
from tests.conftest import FLOOD_HITS

SOURCES = [SourceRef("S1", "https://reuters.com/a", "A", "reuters.com", None, "text")]
SHOTS = [(0.0, 5.0), (5.0, 12.4)]


@pytest.mark.parametrize(("answer", "expected"), [
    ("It flooded [S1].", "It flooded [S1]."),
    ("See https://evil.test/x now.", "See now."),
    ("See https://reuters.com/a.", "See [S1]."),
    ("[Reuters](https://reuters.com/a) said so", "Reuters [S1] said so"),
    ("[Click](https://evil.test) here", "Click here"),
    ("www.evil.test said", "said"),
    ("Two [S1, S9] and [S7].", "Two [S1] and."),
    ("At [0:00-0:05] it says", "At [00:00-00:05] it says"),
    ("At [00:05–00:12] ok", "At [00:05-00:12] ok"),
    ("At [09:00-09:30] no", "At no"),
])
def test_only_real_citations_survive(answer, expected):
    assert enforce_grounding(answer, SOURCES, SHOTS)[0] == expected


def test_timestamps_need_a_video():
    assert enforce_grounding("At [00:00-00:05]", SOURCES, []) == ("At", [])


def reply(gemini, answer, abstained=False, missing=""):
    gemini.answers[schemas.LLMChatAnswer] = schemas.LLMChatAnswer(
        answer=answer, abstained=abstained, missing_information=missing)


def test_grounded_answer_about_a_video(client, gemini, hindi_video):
    reply(gemini, "The footage is from 2019 [S1], shown at [00:00-00:05]. https://evil.test")
    response = client.post("/api/chat", json={
        "video_id": hindi_video, "question": "Why was this marked outdated?"})
    assert response.status_code == 200, response.text
    message = response.json()["message"]
    assert message["abstained"] is False and "evil.test" not in message["content"]
    kinds = {c["kind"]: c for c in message["citations"]}
    assert kinds["source"]["url"] in {h.url for h in FLOOD_HITS}
    assert (kinds["timestamp"]["start_sec"], kinds["timestamp"]["end_sec"]) == (0, 5)
    prompt = gemini.prompt("chat")
    assert "MISLEADING/OUTDATED" in prompt and "<untrusted_evidence>" in prompt

    session_id = response.json()["session_id"]
    client.post("/api/chat", json={"session_id": session_id, "question": "And the source?"})
    history = client.get(f"/api/chat/{session_id}").json()
    assert [m["role"] for m in history["messages"]] == ["user", "assistant"] * 2


def test_uncited_answer_is_withheld(client, gemini, hindi_video):
    reply(gemini, "The mayor resigned yesterday.")
    message = client.post("/api/chat", json={
        "video_id": hindi_video, "question": "Did the mayor resign?"}).json()["message"]
    assert message["abstained"] is True and message["citations"] == []
    assert message["content"] == chatbot.DEFAULT_ABSTENTION


def test_general_mode_searches_and_abstains_without_evidence(client, gemini, searches):
    reply(gemini, "I could not find evidence.", abstained=True, missing="An official report.")
    body = client.post("/api/chat", json={"question": "Is the bridge closed?"}).json()
    assert searches["queries"] == [("Is the bridge closed?", "Is the bridge closed?")]
    assert body["message"]["abstained"] is True
    assert "An official report." in body["message"]["content"]


def test_non_english_question_is_searched_in_both_languages(client, gemini, searches):
    searches["hits"] = FLOOD_HITS
    gemini.answers[schemas.LLMTranslations] = schemas.LLMTranslations(items=[
        {"id": 0, "source_language": "hi", "english": "When was the Delhi flood?"}])
    reply(gemini, "बाढ़ जुलाई 2019 में आई थी [S1]।")
    question = "दिल्ली में बाढ़ कब आई थी?"
    body = client.post("/api/chat", json={"question": question}).json()
    assert searches["queries"] == [("When was the Delhi flood?", question)]
    assert body["message"]["abstained"] is False
    assert body["message"]["content"] == "बाढ़ जुलाई 2019 में आई थी [S1]।"


def test_unknown_session_and_blank_question(client, gemini):
    missing = "00000000-0000-0000-0000-000000000000"
    unknown = client.post("/api/chat", json={"session_id": missing, "question": "hi"})
    assert unknown.status_code == 404
    assert client.get(f"/api/chat/{missing}").status_code == 404
    assert client.post("/api/chat", json={"question": "   "}).status_code == 422
