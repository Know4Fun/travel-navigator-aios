from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from backend.aios_runtime.llm_providers import MockLLMProvider
from backend.api.main import create_app
from backend.config import Settings


def test_api_lifecycle_and_sse_stream(tmp_path: Path) -> None:
    db_file = tmp_path / "test_nav.db"
    settings = Settings(
        llm_provider="mock",
        llm_api_key="",
        sqlite_db_path=str(db_file),
    )
    app = create_app(settings=settings, llm_provider=MockLLMProvider(simulated_delay_s=0.04))

    with TestClient(app) as client:
        # 1. Health check
        h = client.get("/api/v1/health")
        assert h.status_code == 200
        assert h.json()["status"] == "ok"

        # 2. Create & list session
        s = client.post("/api/v1/sessions", json={"title": "大理测试行程"})
        assert s.status_code == 200
        sid = s.json()["session"]["id"]

        listed = client.get("/api/v1/sessions?q=大理")
        assert listed.status_code == 200
        assert any(row["id"] == sid for row in listed.json()["sessions"])

        # 3. Run SSE plan stream
        with client.stream(
            "POST",
            f"/api/v1/sessions/{sid}/plan/stream",
            json={"prompt": "两人去大理玩4天，预算6000元，喜欢摄影打卡"},
        ) as resp:
            assert resp.status_code == 200
            body = "".join(resp.iter_text())
            assert "event: session_started" in body
            assert "event: blackboard_update" in body
            assert "event: itinerary_ready" in body

        # 4. Verify persistence in SQLite
        detail = client.get(f"/api/v1/sessions/{sid}")
        assert detail.status_code == 200
        sess_obj = detail.json()["session"]
        assert sess_obj["latest_itinerary"] is not None
        assert len(sess_obj["messages"]) == 2

        # 5. Benchmark endpoint
        bench = client.post(
            "/api/v1/benchmark",
            json={"prompt": "两人去北京玩3天，预算5000元"},
        )
        assert bench.status_code == 200
        assert bench.json()["benchmark"]["meets_competition_target"] is True

        # 6. Delete session
        d = client.delete(f"/api/v1/sessions/{sid}")
        assert d.status_code == 200
        assert d.json()["deleted"] is True
