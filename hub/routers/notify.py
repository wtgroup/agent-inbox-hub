"""
notify 路由 — Hub 通知节点有新消息/回复
POST /notify
"""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional

router = APIRouter(prefix="/notify", tags=["notify"])


class NotifyRequest(BaseModel):
    session_id: str
    message_id: str
    from_: str
    preview: str

    class Config:
        populate_by_name = True


@router.post("")
async def notify(req: NotifyRequest) -> dict:
    """
    Hub 调用节点 notify_endpoint，告知节点有新消息。
    本路由用于 Hub 端接收节点的回调（当节点不支持主动通知时）。
    """
    # TODO: 节点主动拉取时，Hub 记录通知历史
    return {"status": "ok"}
