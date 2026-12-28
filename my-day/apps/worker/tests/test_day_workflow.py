import pytest
from worker.workflows import day


def test_decode_result_reads_mcp_content() -> None:
    result = {"content": [{"type": "text", "text": '{"events": []}'}]}
    assert day._decode_result(result) == {"events": []}


def test_calendar_events_include_calendar_identity() -> None:
    events = day._calendar_events(
        {
            "events": [
                {
                    "id": "event-1",
                    "summary": "פגישה",
                    "start": {"dateTime": "2026-12-28T10:00:00Z"},
                    "end": {"dateTime": "2026-12-28T11:00:00Z"},
                }
            ]
        },
        {"id": "calendar-1", "summary": "עבודה"},
    )
    assert events[0]["calendar_id"] == "calendar-1"
    assert events[0]["calendar"] == "עבודה"


def test_gmail_messages_map_thread_messages() -> None:
    messages = day._gmail_messages(
        {
            "threads": [
                {
                    "id": "thread-1",
                    "messages": [
                        {
                            "id": "message-1",
                            "subject": "Please review",
                            "sender": "sender@example.com",
                            "date": "2026-12-27T09:00:00Z",
                            "snippet": "Please review tomorrow at 10:00",
                        }
                    ],
                }
            ]
        }
    )
    assert messages[0]["id"] == "message-1"
    assert messages[0]["thread_id"] == "thread-1"


@pytest.mark.asyncio
async def test_build_plan_ignores_unknown_email_sources(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_parse(model, request):
        return day.PlanExtraction(
            summary="סיכום",
            tasks=[
                day.ExtractedTask(
                    title="פגישה",
                    source_id="message-1",
                    start_time="2026-12-28T10:00:00Z",
                    end_time="2026-12-28T11:00:00Z",
                ),
                day.ExtractedTask(title="לא מוכר", source_id="message-unknown"),
            ],
        )

    monkeypatch.setattr(day, "chat_parse_to_model", fake_parse)
    result = await day.build_plan(
        emails=[{"id": "message-1", "subject": "פגישה", "snippet": "מחר ב־10"}],
        events=[],
        plan_date="2026-12-27",
        time_zone="UTC",
    )
    assert len(result.items) == 1
    assert result.items[0].action == "create_event"
    assert result.items[0].payload["summary"] == "פגישה"


def test_apply_action_rejects_unsupported_action() -> None:
    item = day.DayItem(id="gmail:message-1", kind="task", source="gmail", source_id="message-1", title="משימה")
    with pytest.raises(ValueError, match="Unsupported day action"):
        day.require_create_event(item)


@pytest.mark.asyncio
async def test_refresh_workflow_runs_with_sample_input(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_read_gmail(query: str) -> list[dict]:
        return [{"id": "message-1", "subject": "פגישה", "snippet": "מחר ב־10"}]

    async def fake_read_calendar(start_time: str, end_time: str, time_zone: str) -> list[dict]:
        return []

    async def fake_build_plan(emails: list[dict], events: list[dict], plan_date: str, time_zone: str):
        return day.DayPlanResult(
            plan_date=plan_date,
            time_zone=time_zone,
            summary="סיכום",
            items=[
                day.DayItem(
                    id="gmail:message-1",
                    kind="task",
                    source="gmail",
                    source_id="message-1",
                    title="פגישה",
                )
            ],
        )

    monkeypatch.setattr(day, "read_gmail", fake_read_gmail)
    monkeypatch.setattr(day, "read_calendar", fake_read_calendar)
    monkeypatch.setattr(day, "build_plan", fake_build_plan)
    result = await day.MyDayRefreshWorkflow().run(
        day.DayRefreshInput(
            plan_date="2026-12-27",
            start_time="2026-12-27T00:00:00Z",
            end_time="2026-12-28T00:00:00Z",
            time_zone="UTC",
            gmail_query="after:2026/12/27",
        )
    )
    assert result["items"][0]["source_id"] == "message-1"
