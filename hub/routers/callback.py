"""回调路由"""
from fastapi import APIRouter
from pydantic import BaseModel
from hub.services.delivery import handle_callback

router = APIRouter(prefix="/callback", tags=["callback"])


class CallbackRequest(BaseModel):
    from_node: str
    to_node: str
    reply_to: str = None
    content: str
    type: str = "response"


@router.post("")
async def receive_callback(req: CallbackRequest):
    return await handle_callback(
        from_node=req.from_node,
        to_node=req.to_node,
        reply_to=req.reply_to,
        content=req.content,
        msg_type=req.type,
    )
