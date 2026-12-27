import json
from datetime import UTC, datetime, time, timedelta
from datetime import date as date_type
from typing import Any
from zoneinfo import ZoneInfo

from db.engine import get_session_maker
from db.models.day_plan import DayPlan
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import select
from mistralai_capabilities.workflows.client import start_workflow
from worker.workflows.day import (
    ApplyDayActionInput,
    DayItem,
    DayPlanResult,
    DayRefreshInput,
    MyDayApplyActionWorkflow,
    MyDayRefreshWorkflow,
)

router = APIRouter()


class RefreshRequest(BaseModel):
    time_zone: str = "UTC"
    date: str | None = None


class DayPlanResponse(BaseModel):
    id: str | None = None
    plan_date: str | None = None
    status: str = "empty"
    summary: str = ""
    items: list[DayItem] = Field(default_factory=list)


async def _latest_record() -> DayPlan | None:
    async with get_session_maker()() as session:
        result = await session.execute(select(DayPlan).order_by(DayPlan.updated_at.desc()))
        return result.scalars().first()


def _response(record: DayPlan | None) -> DayPlanResponse:
    if record is None:
        return DayPlanResponse()
    return DayPlanResponse(
        id=record.id,
        plan_date=record.plan_date,
        status=record.status,
        summary=record.summary,
        items=[DayItem.model_validate(item) for item in record.items],
    )


def _plan_from_result(result: Any) -> DayPlanResult:
    if isinstance(result, DayPlanResult):
        return result
    if isinstance(result, str):
        result = json.loads(result)
    if isinstance(result, dict):
        return DayPlanResult.model_validate(result)
    raise HTTPException(status_code=502, detail="The day workflow returned an invalid result")


def _external_id(result: Any) -> str | None:
    if isinstance(result, str):
        result = json.loads(result)
    if isinstance(result, dict):
        return result.get("external_id")
    return getattr(result, "external_id", None)


@router.get("/current", operation_id="day_current")
async def current_day() -> DayPlanResponse:
    return _response(await _latest_record())


@router.post("/refresh", operation_id="day_refresh")
async def refresh_day(request: RefreshRequest) -> DayPlanResponse:
    try:
        zone = ZoneInfo(request.time_zone)
    except Exception as error:
        raise HTTPException(status_code=422, detail="Invalid time zone") from error
    now = datetime.now(zone)
    plan_date = date_type.fromisoformat(request.date) if request.date else now.date()
    start = datetime.combine(plan_date, time.min, tzinfo=zone)
    end = start + timedelta(days=1)
    workflow_input = DayRefreshInput(
        plan_date=plan_date.isoformat(),
        start_time=start.isoformat(),
        end_time=end.isoformat(),
        time_zone=request.time_zone,
        gmail_query=f"after:{plan_date:%Y/%m/%d}",
    )
    run = await start_workflow(
        MyDayRefreshWorkflow,
        workflow_input,
        wait_for_result=True,
        timeout_seconds=90,
    )
    plan = _plan_from_result(run.result)
    async with get_session_maker()() as session:
        record = await session.get(DayPlan, run.execution_id)
        if record is None:
            record = DayPlan(id=run.execution_id, plan_date=plan.plan_date, status="pending_approval")
        record.plan_date = plan.plan_date
        record.status = "pending_approval"
        record.summary = plan.summary
        record.items = [item.model_dump(mode="json") for item in plan.items]
        record.updated_at = datetime.now(UTC)
        session.add(record)
        await session.commit()
    return _response(record)


@router.post("/items/{item_id}/approve", operation_id="day_approve_item")
async def approve_item(item_id: str) -> DayPlanResponse:
    record = await _latest_record()
    if record is None:
        raise HTTPException(status_code=404, detail="No day plan found")
    items = [DayItem.model_validate(item) for item in record.items]
    item = next((candidate for candidate in items if candidate.id == item_id), None)
    if item is None:
        raise HTTPException(status_code=404, detail="Day item not found")
    if item.action != "create_event":
        raise HTTPException(status_code=409, detail="This item has no external action")
    run = await start_workflow(
        MyDayApplyActionWorkflow,
        ApplyDayActionInput(item=item),
        wait_for_result=True,
        timeout_seconds=60,
    )
    item.status = "applied"
    item.external_id = _external_id(run.result)
    async with get_session_maker()() as session:
        stored = await session.get(DayPlan, record.id)
        if stored is None:
            raise HTTPException(status_code=404, detail="Day plan not found")
        stored.items = [candidate.model_dump(mode="json") for candidate in items]
        stored.status = "approved"
        stored.updated_at = datetime.now(UTC)
        session.add(stored)
        await session.commit()
        return _response(stored)


@router.post("/items/{item_id}/reject", operation_id="day_reject_item")
async def reject_item(item_id: str) -> DayPlanResponse:
    record = await _latest_record()
    if record is None:
        raise HTTPException(status_code=404, detail="No day plan found")
    items = [DayItem.model_validate(item) for item in record.items]
    item = next((candidate for candidate in items if candidate.id == item_id), None)
    if item is None:
        raise HTTPException(status_code=404, detail="Day item not found")
    item.status = "rejected"
    async with get_session_maker()() as session:
        stored = await session.get(DayPlan, record.id)
        if stored is None:
            raise HTTPException(status_code=404, detail="Day plan not found")
        stored.items = [candidate.model_dump(mode="json") for candidate in items]
        stored.status = "reviewed"
        stored.updated_at = datetime.now(UTC)
        session.add(stored)
        await session.commit()
        return _response(stored)
