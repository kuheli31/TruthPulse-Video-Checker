import csv
import io
from datetime import timedelta

import pytest
from sqlalchemy import func, select, update

from backend import schemas
from backend.models import (
    ChatMessage, ChatSession, Claim, EvidenceChunk, EvidenceSource, Video, VideoShot, utcnow,
)
from backend.routers.export import safe_cell
from backend.services import extraction, gemini_client, pipeline
from tests.conftest import FLOOD_HITS, HINDI, mp4_bytes

WORKER = {"X-Worker-Key": "test-worker-key"}


def submit(client, **data):
    response = client.post(
        "/api/videos/analyze", files={"file": ("x.mp4", mp4_bytes(), "video/mp4")}, data=data)
    assert response.status_code == 202, response.text
    return response.json()["video_id"]


def result(client, video_id):
    return client.get(f"/api/videos/{video_id}/result").json()


def test_old_footage_shared_as_news_is_outdated(client, gemini, searches, settings, hindi_video):
    status = client.get(f"/api/videos/{hindi_video}/status").json()
    assert (status["status"], status["progress_pct"]) == ("completed", 100), status
    data = result(client, hindi_video)
    assert data["video"]["title"] == "flood clip"
    assert data["video"]["overall_verdict"] == "MISLEADING/OUTDATED"
    assert data["video"]["detected_language"] == "hi"
    claim = data["claims"][0]
    assert claim["claim_text_original"] == HINDI
    assert claim["event_date_extracted"] == "2019-07-01"
    stances = {e["domain"]: e["stance"] for e in claim["evidence"]}
    assert stances == {"reuters.com": "SUPPORTS", "example.com": "NEUTRAL"}
    assert data["shots"][0]["asr_text_english"] == "There is a flood in Delhi"
    assert data["shots"][0]["combined_claim_flag"] is True
    assert searches["queries"] == [("Delhi flood", "दिल्ली बाढ़")]
    assert not list(settings.upload_dir.glob("*")), "temp upload must be deleted"
    assert client.get("/api/videos").json()["total"] == 1


def test_human_correction_and_export(client, hindi_video):
    claim_id = result(client, hindi_video)["claims"][0]["id"]
    patched = client.patch(f"/api/claims/{claim_id}", json={"human_corrected_text": "=ठीक पाठ"})
    assert patched.json()["human_corrected_text"] == "=ठीक पाठ"
    exported = client.get(f"/api/export/{hindi_video}?format=json")
    assert exported.json()["claims"][0]["human_corrected_text"] == "=ठीक पाठ"
    response = client.get(f"/api/export/{hindi_video}?format=csv")
    assert "attachment" in response.headers["content-disposition"]
    rows = list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))))
    assert rows[0]["event_id"] == "delhi-2019" and rows[0]["claim_text_original"] == HINDI
    assert rows[0]["human_corrected_text"] == "'=ठीक पाठ"
    assert rows[0]["supporting_urls"] == "https://www.reuters.com/flood"
    assert safe_cell(-1.5) == -1.5
    assert client.get(f"/api/export/{hindi_video}?format=xml").status_code == 422


def test_delete_removes_everything(client, db, gemini, hindi_video):
    gemini.answers[schemas.LLMChatAnswer] = schemas.LLMChatAnswer(
        answer="2019 [S1]", abstained=False, missing_information="")
    client.post("/api/chat", json={"video_id": hindi_video, "question": "When was this?"})
    assert client.delete(f"/api/videos/{hindi_video}").status_code == 204
    for model in (Video, VideoShot, Claim, EvidenceChunk, EvidenceSource, ChatSession, ChatMessage):
        assert db.scalar(select(func.count()).select_from(model)) == 0, model
    assert client.delete(f"/api/videos/{hindi_video}").status_code == 404


def test_same_source_is_stored_once(client, db, hindi_video):
    second = submit(client)
    assert client.get(f"/api/videos/{second}/status").json()["status"] == "completed"
    count = select(func.count()).select_from(EvidenceSource)
    assert db.scalar(count) == len(FLOOD_HITS)
    client.delete(f"/api/videos/{hindi_video}")
    db.rollback()
    assert db.scalar(count) == len(FLOOD_HITS), "still used by the second video"


def test_broken_model_output_means_unverified(client, gemini, hindi_video):
    gemini.answers[schemas.LLMAssessments] = gemini_client.GeminiParseError("bad json")
    claim = result(client, submit(client))["claims"][0]
    assert claim["verdict"] == "UNVERIFIED" and claim["confidence"] == 0


def test_no_evidence_means_unverified(client, searches, hindi_video):
    searches["hits"] = []
    data = result(client, submit(client))
    assert data["video"]["overall_verdict"] == "UNVERIFIED"
    assert data["claims"][0]["evidence"] == []


def test_gemini_failure_is_reported(client, monkeypatch, settings):
    def fail(path, hint):
        raise gemini_client.GeminiError("The free Gemini quota is used up for now.")

    monkeypatch.setattr(extraction, "extract_from_file", fail)
    status = client.get(f"/api/videos/{submit(client)}/status").json()
    assert status["status"] == "failed" and "quota" in status["error_message"]
    assert not list(settings.upload_dir.glob("*"))


def test_missing_key_is_explained(client, settings, monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "")
    response = client.post(
        "/api/videos/analyze", files={"file": ("x.mp4", mp4_bytes(), "video/mp4")})
    assert response.status_code == 503 and "GEMINI_API_KEY" in response.json()["detail"]


def test_stuck_jobs_fail_and_cannot_come_back(client, db):
    stuck, fresh = (Video(title="t", source_type="upload", status="verifying") for _ in range(2))
    db.add_all([stuck, fresh])
    db.commit()
    old = utcnow() - timedelta(seconds=400)
    db.execute(update(Video).where(Video.id == stuck.id).values(updated_at=old))
    db.commit()
    body = client.get(f"/api/videos/{stuck.id}/status").json()
    assert body["status"] == "failed" and "submit the video again" in body["error_message"]
    assert client.get(f"/api/videos/{fresh.id}/status").json()["status"] == "verifying"
    with pytest.raises(pipeline.JobAborted):
        pipeline.set_stage(stuck.id, "verifying", 90, "late update")


def test_gpu_worker_flow(client, db, settings, hindi_video, monkeypatch):
    monkeypatch.setattr(settings, "extraction_mode", "worker_queue")
    video_id = submit(client, language_hint="hi")
    old = utcnow() - timedelta(hours=5)
    db.execute(update(Video).where(Video.id == video_id).values(updated_at=old))
    db.commit()
    assert client.get(f"/api/videos/{video_id}/status").json()["status"] == "queued"

    assert client.post("/api/worker/claim-job").status_code == 401
    assert client.post("/api/worker/claim-job", headers={"X-Worker-Key": "no"}).status_code == 401
    job = client.post("/api/worker/claim-job", headers=WORKER).json()
    assert job["video_id"] == video_id and job["language_hint"] == "hi"
    assert client.post("/api/worker/claim-job", headers=WORKER).status_code == 204
    assert client.get(job["media_path"], headers=WORKER).content == mp4_bytes()

    url = f"/api/worker/{video_id}/submit-extraction"
    submitted = client.post(url, headers=WORKER, json={
        "detected_language": "hi", "language_confidence": 0.9, "duration_sec": 12,
        "shots": [{"start_sec": 0, "end_sec": 5, "asr_text": HINDI, "ocr_text": "NEWS"},
                  {"start_sec": 5, "end_sec": 6}]})
    assert submitted.status_code == 202, submitted.text
    data = result(client, video_id)
    assert data["video"]["status"] == "completed" and len(data["shots"]) == 1
    assert data["claims"][0]["verdict"] == "MISLEADING/OUTDATED"
    assert not list(settings.upload_dir.glob("*"))
    assert client.post(url, headers=WORKER, json={}).status_code == 409


@pytest.mark.parametrize(("url", "expected"), [
    ("https://youtu.be/dQw4w9WgXcQ?t=1", "dQw4w9WgXcQ"),
    ("https://www.youtube.com/shorts/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
    ("https://m.youtube.com/watch?a=b&v=dQw4w9WgXcQ", "dQw4w9WgXcQ"),
    ("https://youtube.com.evil.test/watch?v=dQw4w9WgXcQ", None),
    ("https://www.youtube.com/watch?v=short", None),
])
def test_youtube_ids(url, expected):
    assert extraction.youtube_id(url) == expected


def test_caption_merging_keeps_sung_words():
    merged = extraction.merge_captions([("[♪♪♪]", 0, 1), ("♪ Never gonna ♪", 1, 2)], "en", 120)
    assert [s.asr for s in merged] == ["Never gonna"]


def test_caption_merging_respects_limits():
    lines = [("[Music]", 0, 2), ("one", 2, 4), ("two", 5, 4), ("three", 9, 4), ("late", 130, 3)]
    merged = extraction.merge_captions(lines, "en", 120)
    assert [(s.start, s.end, s.asr) for s in merged] == [(2, 9, "one two"), (9, 13, "three")]


@pytest.mark.parametrize(("text", "seconds"), [
    ("1:05", 65), ("00:01:05", 65), ("12.5s", 12.5), ("bad", None), ("-1:00", None)])
def test_timestamps(text, seconds):
    assert extraction.parse_timestamp(text) == seconds
