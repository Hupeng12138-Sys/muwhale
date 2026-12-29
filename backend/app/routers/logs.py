from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, StrictBool
from app.database import get_conn
from app.quark302.runtime import runtime
from app.services.permissions import require_access, require_permission

router = APIRouter(tags=["log-management"], dependencies=[Depends(require_access), Depends(require_permission("clear_logs"))])


class ClearLogsRequest(BaseModel):
    confirmed: StrictBool = False
    scope: Literal["all", "playback", "redirect", "playlist", "proxy", "compat", "error", "sync"] = "all"


@router.post("/api/subscriptions/logs/clear")
async def clear_schedule_logs(req: ClearLogsRequest):
    if not req.confirmed:
        raise HTTPException(400, "请确认清空调度日志")
    with get_conn() as conn:
        count = conn.execute("DELETE FROM transfer_logs").rowcount
    return {"ok": True, "deleted": count, "message": f"已清空 {count} 条转存与调度日志"}


@router.post("/api/quark302/logs/clear")
async def clear_playback_logs(req: ClearLogsRequest):
    if not req.confirmed:
        raise HTTPException(400, "请确认清空播放日志")
    events = runtime.lib.events
    def matches(event):
        return (req.scope == "all" or (req.scope == "playback" and event["kind"] != "sync") or event["kind"] == req.scope)
    retained = [event for event in events if not matches(event)]
    count = len(events) - len(retained)
    events.clear()
    events.extend(retained)
    return {"ok": True, "deleted": count, "message": f"已清空 {count} 条对应活动日志"}
