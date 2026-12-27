import pytest
from api.routers.api.v1 import require_caller
from api.routers.api.v1 import day as day_module
from db.models.day_plan import DayPlan
from fastapi import FastAPI
from fastapi.testclient import TestClient
from worker.workflows.day import DayItem

from conftest import build_app


@pytest.fixture
def app() -> FastAPI:
    app = build_app()
    app.dependency_overrides[require_caller] = lambda: ("caller", "token")
    return app


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


@pytest.mark.asyncio
async def test_current_returns_empty_plan(monkeypatch: pytest.MonkeyPatch, client: TestClient) -> None:
    async def no_record():
        return None

    monkeypatch.setattr(day_module, "_latest_record", no_record)
    response = client.get("/api/v1/day/current")
    assert response.status_code == 200
    assert response.json()["status"] == "empty"


def test_approve_rejects_item_without_external_action(
    monkeypatch: pytest.MonkeyPatch,
    client: TestClient,
) -> None:
    item = DayItem(id="gmail:message-1", kind="task", source="gmail", source_id="message-1", title="משימה")
    record = DayPlan(
        id="plan-1",
        plan_date="2026-12-27",
        status="pending_approval",
        items=[item.model_dump(mode="json")],
    )

    async def fake_record():
        return record

    monkeypatch.setattr(day_module, "_latest_record", fake_record)
    response = client.post("/api/v1/day/items/gmail:message-1/approve")
    assert response.status_code == 409
