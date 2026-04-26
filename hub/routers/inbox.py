"""
inbox 路由 — POST /inbox/send 发消息（支持会话管理）
"""
from fastapi import APIRouter, HTTPException, BackgroundTasks, Request, Response, Body
from hub.models.message import Message, MessageStatus
from hub.models.session import Session
from hub.storage.session_storage import write_message, _next_seq
from hub.services.delivery import DeliveryService
from hub.services.loop_prevention import get_loop_prevention_service
from hub.services.session import get_session_manager
from hub.utils.trace import generate_trace_id, set_trace_id, get_trace_id, TraceIdLoggerAdapter
import os
import logging
from typing import Optional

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
async def send_message(
    request: Request,
    background: BackgroundTasks,
    response: Response,
    session_id: Optional[str] = Body(None, description="可选，继续现有会话"),
    max_turns: int = Body(10, description="最大轮次限制"),
    requires_response: bool = Body(False, description="是否需要通过 Hub 返回响应")
) -> dict:
    import logging
    logger = _get_logger()

    # # 生成 traceId 并注入 logger extra（asyncio-safe）
    # import uuid, secrets
    # trace_id = generate_trace_id(f"{uuid.uuid4()}{secrets.token_hex(8)}".encode())
    # set_trace_id(trace_id)
    # response.headers["X-Trace-Id"] = trace_id

    # 解析请求体
    body = await request.json()
    
    # 向后兼容：支持老格式的 from/to 字段
    sender = body.get("from") or body.get("sender") or ""
    receiver = body.get("to") or body.get("receiver") or ""
    content = body.get("content", "")
    reply_to = body.get("reply_to")
    
    # 如果是新格式，从请求参数中获取会话相关字段
    if session_id is None:
        session_id = body.get("session_id")
    if "max_turns" in body:
        max_turns = body.get("max_turns", 10)
    if "requires_response" in body:
        requires_response = body.get("requires_response", False)

    if not sender:
        raise HTTPException(400, "Missing 'from' field")
    if not receiver:
        raise HTTPException(400, "Missing 'to' field")
    if not Message.validate_account_name(sender):
        raise HTTPException(400, f"Invalid 'from' account: {sender}")
    if not Message.validate_account_name(receiver):
        raise HTTPException(400, f"Invalid 'to' account: {receiver}")

    # ── 会话管理 ──────────────────────────────────────────────────
    session_manager = get_session_manager()
    file_session_id = Session.make_session_id(sender, receiver)  # 文件存储会话ID
    
    try:
        if session_id:
            # 继续现有会话（使用会话管理服务）
            session, error = session_manager.continue_session(session_id, content)
            if not session:
                raise HTTPException(404, detail=error)
            
            # 使用会话中的发送方和接收方
            actual_sender = session.sender
            actual_receiver = session.receiver
            actual_max_turns = session.max_turns
            actual_requires_response = session.requires_response
            
            logger.info(f"继续会话 {session_id}: {actual_sender} -> {actual_receiver}, 轮次 {session.turn_count}/{actual_max_turns}")
            
        else:
            # 创建新会话
            session, error = session_manager.create_session(
                sender=sender,
                receiver=receiver,
                content=content,
                max_turns=max_turns,
                requires_response=requires_response
            )
            if not session:
                raise HTTPException(429, detail=error)  # 限流错误
            
            session_id = session.session_id
            actual_sender = session.sender
            actual_receiver = session.receiver
            actual_max_turns = session.max_turns
            actual_requires_response = session.requires_response
            
            logger.info(f"创建会话 {session_id}: {actual_sender} -> {actual_receiver}, 轮次限制 {actual_max_turns}")
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"会话管理失败: {e}", exc_info=True)
        raise HTTPException(500, detail=str(e))
    
    # ── 文件存储（使用文件会话ID） ──────────────────────────────
    seq = _next_seq(file_session_id)
    msg_id = Message.generate_id(actual_sender, actual_receiver, seq)

    msg = Message(
        id=msg_id,
        sender=actual_sender,
        receiver=actual_receiver,
        content=content,
        reply_to=reply_to,  # reply_to 仅作关联标记，不改变独立文件逻辑
        status=MessageStatus.PENDING,
    )

    # ── 防循环检测 ──────────────────────────────────────────────
    loop_service = get_loop_prevention_service()
    from hub.services.config import INBOX_ROOT
    meta_dir = INBOX_ROOT / ".meta"
    
    ok, error = loop_service.validate_message(msg, meta_dir)
    if not ok:
        logger.warning(f"[loop_prevention] 消息被拒绝: {error}")
        raise HTTPException(429, f"防循环检测: {error}")
    
    # ──────────────────────────────────────────────────────────

    write_message(msg)

    # 后台异步投递到目标 Agent
    background.add_task(_deliver_async, msg, trace_id)

    return {
        "status": "ok",
        "id": msg_id,
        "session_id": session_id,  # 返回会话管理ID
        "file_session_id": file_session_id,  # 返回文件会话ID
        "reply_to": reply_to,  # 返回 reply_to 便于调用方关联
        "delivered_at": None,
        "turn_count": session.turn_count,
        "max_turns": actual_max_turns,
        "remaining_turns": max(0, actual_max_turns - session.turn_count),
        "requires_response": actual_requires_response,
        "rate_limit_info": {
            "concurrent_sessions": session_manager.get_stats()["node_stats"].get(actual_receiver, {}).get("concurrent_sessions", 0),
            "recent_messages": session_manager.get_stats()["node_stats"].get(actual_receiver, {}).get("recent_messages_total", 0)
        }
    }