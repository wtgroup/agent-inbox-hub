"""
会话路由 — GET /inbox/conversations/{session_id} 查看会话消息
GET /inbox/{node}/conversations 列出某节点参与的会话
"""
from fastapi import APIRouter, HTTPException, Query
from typing import Optional
from hub.models.session import Session
from hub.storage.session_storage import list_messages, list_sessions

router = APIRouter(prefix="/inbox", tags=["conversations"])


@router.get("/conversations/{session_id}")
async def get_conversation(
    session_id: str,
    limit: int = Query(50, ge=1, le=200),
    after_id: Optional[str] = Query(None),
) -> dict:
    if not Session.validate_session_id(session_id):
        raise HTTPException(400, f"Invalid session_id format: {session_id}")

    messages = list_messages(session_id, limit=limit, after_id=after_id)

    return {
        "session_id": session_id,
        "messages": [
            {
                "id": m.id,
                "from": m.sender,
                "to": m.receiver,
                "content": m.content,
                "reply_to": m.reply_to,
                "status": m.status.value,
                "created_at": m.created_at,
                "delivered_at": m.delivered_at,
                "replied_at": m.replied_at,
                "error": m.error,
            }
            for m in messages
        ],
        "total": len(messages),
    }


@router.get("/conversations")
async def list_all_conversations() -> dict:
    """列出所有会话（不依赖节点注册表，直接读文件系统）"""
    sessions = list_sessions()
    return {"conversations": sessions}


@router.get("/{node}/conversations")
async def get_node_conversations(node: str) -> dict:
    """列出某节点参与的所有会话"""
    sessions = list_sessions(node_name=node)
    return {"node": node, "conversations": sessions}
