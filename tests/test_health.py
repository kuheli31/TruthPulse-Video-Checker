from sqlalchemy import inspect

from backend.database import engine


def test_health_reports_state_without_secrets(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok" and body["db_ok"] is True
    assert body["extraction_mode"] == "cloud_light"
    assert body["gemini_configured"] is True
    assert body["search_connectors"]["ddg"] is True
    assert body["search_connectors"]["tavily"] is False
    assert "test-key" not in response.text and "test-worker-key" not in response.text


def test_migration_creates_exactly_the_nine_tables(client):
    tables = set(inspect(engine).get_table_names()) - {"alembic_version"}
    assert tables == {
        "videos", "video_shots", "claims", "translation_cache", "evidence_sources",
        "evidence_chunks", "chat_sessions", "chat_messages", "api_usage_logs",
    }
