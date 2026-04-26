"""
inbox 路由 — POST /inbox/send 发消息
"""
from fastapi import APIRouter, HTTPException, BackgroundTasks, Request, Response
from hub.models.message import Message, MessageStatus
from hub.models.session import Session
from hub.storage.session_storage import write_message, _next_seq
from hub.services.delivery import DeliveryService
from hub.services.loop_prevention import get_loop_prevention_service
from hub.utils.trace import generate_trace_id, set_trace_id, get_trace_id, TraceIdLoggerAdapter
import os

router = APIRouter(prefix="/inbox", tags=["inbox"])

_delivery: DeliveryService | None = None
_inbox_logger_base = None


def set_delivery(d: DeliveryService) -> None:
    global _delivery
    _delivery = d


def get_delivery() -> DeliveryService:
    if _delivery is None:
        raise RuntimeError("DeliveryService not initialized")
    return _delivery


def set_inbox_logger(logger) -> None:
    global _inbox_logger_base
    _inbox_logger_base = TraceIdLoggerAdapter(logger, {})


def _get_logger():
    import logging
    return _inbox_logger_base or logging.getLogger("hub.inbox")


async def _deliver_async(msg: Message, trace_id: str) -> None:
    set_trace_id(trace_id)
    delivery = get_delivery()
    await delivery.deliver(msg)


@router.post("/send")
async def send_message(request: Request, background: BackgroundTasks, response: Response) -> dict:
    import logging
    logger = _get_logger()

    # 生成 traceId 并注入 logger extra（asyncio-safe）
    # 每次请求生成随机 traceId（UUID + 随机字符 → hash），同请求同 traceId
    import uuid, secrets
    trace_id = generate_trace_id(f"{uuid.uuid4()}{secrets.token_hex(8)}".encode())
    set_trace_id(trace_id)
    response.headers["X-Trace-Id"] = trace_id

    body = await request.json()
    logger.warning(f"[inbox] RAW BODY ({len(body)} chars): {body}")
    sender = body.get("from") or body.get("sender") or ""
    receiver = body.get("to") or body.get("receiver") or ""
    content = body.get("content", "")
    reply_to = body.get("reply_to")

    if not sender:
        raise HTTPException(400, "Missing 'from' field")
    if not receiver:
        raise HTTPException(400, "Missing 'to' field")
    if not Message.validate_account_name(sender):
        raise HTTPException(400, f"Invalid 'from' account: {sender}")
    if not Message.validate_account_name(receiver):
        raise HTTPException(400, f"Invalid 'to' account: {receiver}")

    # ── reply 场景：每个 reply 都是独立新消息文件 ───────────────── @陛下 已调整：移除追加逻辑，改为新建文件
    session_id = Session.make_session_id(sender, receiver)
    seq = _next_seq(session_id)
    msg_id = Message.generate_id(sender, receiver, seq)

    msg = Message(
        id=msg_id,
        sender=sender,
        receiver=receiver,
        content=content,
        reply_to=reply_to,  # reply_to 仅作关联标记，不改变独立文件逻辑
        status=MessageStatus.PENDING,
    )

    # ── 防循环检测 ──────────────────────────────────────────────────
    loop_service = get_loop_prevention_service()
    from hub.services.config import INBOX_ROOT
    meta_dir = INBOX_ROOT / ".meta"
    
    ok, error = loop_service.validate_message(msg, meta_dir)
    if not ok:
        logger.warning(f"[loop_prevention] 消息被拒绝: {error}")
        raise HTTPException(429, f"防循环检测: {error}")
    
    # ────────────────────────────────────────────────────────────────

    write_message(msg)

    # 后台异步投递到目标 Agent
    background.add_task(_deliver_async, msg, trace_id)

    return {
        "status": "ok",
        "id": msg_id,
        "session_id": session_id,
        "reply_to": reply_to,  # 返回 reply_to 便于调用方关联
        "delivered_at": None,
    }
