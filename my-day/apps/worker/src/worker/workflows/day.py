import json
from typing import Any

import mistralai.workflows as workflows
from pydantic import BaseModel, Field
from mistralai.workflows import Depends
from mistralai.workflows.plugins.mistralai import (
    ChatCompletionRequest,
    UserMessage,
    chat_parse_to_model,
)
from mistralai.workflows.plugins.mistralai.connectors import (
    ConnectorClient,
    connector,
    uses_connectors,
)

gmail = connector("gmail")
google_calendar = connector("google_calendar")


class DayRefreshInput(BaseModel):
    plan_date: str
    start_time: str
    end_time: str
    time_zone: str = "UTC"
    gmail_query: str


class DayItem(BaseModel):
    id: str
    kind: str
    source: str
    source_id: str
    title: str
    details: str = ""
    start_time: str | None = None
    end_time: str | None = None
    status: str = "pending"
    action: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    external_id: str | None = None


class DayPlanResult(BaseModel):
    plan_date: str
    time_zone: str
    summary: str
    items: list[DayItem]


class ExtractedTask(BaseModel):
    title: str
    details: str = ""
    source_id: str
    start_time: str | None = None
    end_time: str | None = None


class PlanExtraction(BaseModel):
    summary: str
    tasks: list[ExtractedTask]


class ApplyDayActionInput(BaseModel):
    item: DayItem


def _decode_result(result: Any) -> Any:
    if isinstance(result, dict) and isinstance(result.get("content"), list):
        content = result["content"]
        if content and isinstance(content[0], dict) and "text" in content[0]:
            return json.loads(content[0]["text"])
    return result


def _text(value: Any, max_length: int = 500) -> str:
    text = str(value or "")
    return text if len(text) <= max_length else text[:max_length] + "…"


def _gmail_messages(data: Any) -> list[dict]:
    threads = data.get("threads", []) if isinstance(data, dict) else []
    messages = []
    for thread in threads:
        for message in thread.get("messages", []):
            message_id = message.get("id") or thread.get("id")
            if not message_id:
                continue
            messages.append(
                {
                    "id": message_id,
                    "thread_id": thread.get("id"),
                    "subject": _text(message.get("subject"), 200),
                    "sender": _text(message.get("sender"), 200),
                    "date": message.get("date"),
                    "snippet": _text(message.get("snippet") or message.get("plaintextBody")),
                }
            )
    return messages


@workflows.activity(name="my-day-read-gmail")
async def read_gmail(
    query: str,
    client: ConnectorClient = Depends(gmail),
) -> list[dict]:
    result = await client.call_tool(
        tool_name="search_threads",
        arguments={"query": query, "pageSize": 10},
    )
    return _gmail_messages(_decode_result(result))


def _calendar_events(data: Any, calendar: dict) -> list[dict]:
    events = data.get("events", []) if isinstance(data, dict) else []
    return [
        {
            "id": event["id"],
            "calendar_id": calendar.get("id"),
            "calendar": _text(calendar.get("summary") or "לוח שנה", 200),
            "title": _text(event.get("summary") or "ללא כותרת", 200),
            "details": _text(event.get("description") or event.get("location")),
            "start_time": (event.get("start") or {}).get("dateTime")
            or (event.get("start") or {}).get("date"),
            "end_time": (event.get("end") or {}).get("dateTime")
            or (event.get("end") or {}).get("date"),
        }
        for event in events
        if event.get("id")
    ]


@workflows.activity(name="my-day-read-calendar")
async def read_calendar(
    start_time: str,
    end_time: str,
    time_zone: str,
    client: ConnectorClient = Depends(google_calendar),
) -> list[dict]:
    calendars_result = await client.call_tool(
        tool_name="list_calendars",
        arguments={"pageSize": 50},
    )
    calendars_data = _decode_result(calendars_result)
    calendars = calendars_data.get("calendars", []) if isinstance(calendars_data, dict) else []
    if not calendars:
        calendars = [{"id": None, "summary": "primary"}]
    events = []
    for calendar in calendars:
        arguments = {
            "startTime": start_time,
            "endTime": end_time,
            "timeZone": time_zone,
            "pageSize": 50,
            "orderBy": "startTime",
        }
        if calendar.get("id"):
            arguments["calendarId"] = calendar["id"]
        result = await client.call_tool(tool_name="list_events", arguments=arguments)
        events.extend(_calendar_events(_decode_result(result), calendar))
    return events


@workflows.activity(name="my-day-build-plan")
async def build_plan(
    emails: list[dict],
    events: list[dict],
    plan_date: str,
    time_zone: str,
) -> DayPlanResult:
    prompt = (
        "Extract only explicit action items from the emails below. Do not invent tasks, dates, times, "
        "recipients, or details. Use start_time and end_time only when the email explicitly contains "
        "a date and time; otherwise leave them null. Events are context only. Write summary in Hebrew. "
        f"Plan date: {plan_date}. Time zone: {time_zone}.\n"
        + json.dumps({"emails": emails, "events": events}, ensure_ascii=False)
    )
    request = ChatCompletionRequest(
        model="mistral-small-latest",
        messages=[UserMessage(content=prompt)],
    )
    extraction = await chat_parse_to_model(PlanExtraction, request)
    known_email_ids = {email["id"] for email in emails}
    items = [
        DayItem(
            id=f"calendar:{event.get('calendar_id') or 'primary'}:{event['id']}",
            kind="event",
            source="google_calendar",
            source_id=event["id"],
            title=event["title"],
            details=event["details"],
            start_time=event["start_time"],
            end_time=event["end_time"],
            status="confirmed",
        )
        for event in events
    ]
    for task in extraction.tasks:
        if task.source_id not in known_email_ids:
            continue
        action = None
        payload: dict[str, Any] = {}
        if task.start_time and task.end_time:
            action = "create_event"
            payload = {
                "summary": task.title,
                "startTime": task.start_time,
                "endTime": task.end_time,
                "description": task.details,
                "timeZone": time_zone,
            }
        items.append(
            DayItem(
                id=f"gmail:{task.source_id}",
                kind="task",
                source="gmail",
                source_id=task.source_id,
                title=task.title,
                details=task.details,
                start_time=task.start_time,
                end_time=task.end_time,
                action=action,
                payload=payload,
            )
        )
    return DayPlanResult(
        plan_date=plan_date,
        time_zone=time_zone,
        summary=extraction.summary,
        items=items,
    )


@workflows.activity(name="my-day-create-calendar-event", retry_policy_max_attempts=1)
async def create_calendar_event(
    payload: dict[str, Any],
    client: ConnectorClient = Depends(google_calendar),
) -> dict:
    result = await client.call_tool(tool_name="create_event", arguments=payload)
    data = _decode_result(result)
    return {"external_id": data.get("id") if isinstance(data, dict) else None}


@workflows.workflow.define(name="my_day_refresh", on_behalf_of=True)
@uses_connectors(gmail, google_calendar)
class MyDayRefreshWorkflow:
    @workflows.workflow.entrypoint
    async def run(self, input: DayRefreshInput) -> DayPlanResult:
        emails = await read_gmail(input.gmail_query)
        events = await read_calendar(input.start_time, input.end_time, input.time_zone)
        return await build_plan(emails, events, input.plan_date, input.time_zone)


def require_create_event(item: DayItem) -> None:
    if item.action != "create_event":
        raise ValueError("Unsupported day action")


@workflows.workflow.define(name="my_day_apply_action", on_behalf_of=True)
@uses_connectors(google_calendar)
class MyDayApplyActionWorkflow:
    @workflows.workflow.entrypoint
    async def run(self, input: ApplyDayActionInput) -> dict:
        require_create_event(input.item)
        return await create_calendar_event(input.item.payload)
