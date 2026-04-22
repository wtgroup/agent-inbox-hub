"""
Hub Integration 路由 — Hub 作为"消息平台"被 Hermes HubAdapter 调用

POST /receive
  Hermes HubAdapter 收到 Agent 响应后，POST 到本端点。
  
  请求格式（HubAdapter.send 定义）：
    {
      "chat_id": "hub:msg_id",   # 包含 Hub 原始消息 ID
      "content": "Agent 的回复文本"
    }
  
  Hub 根据 msg_id 找到消息文件，更新状态和 reply 内容。
"""
from fastapi import APIRouter, Request
from pydantic import BaseModel
from typing import Optional
import logging

from hub.storage.session_storage import (
    find_message_file,
    update_message_status,
    _read_json,
    _write_json,
)
from hub.models.message import MessageStatus

router = APIRouter(prefix="", tags=["hub_integration"])

logger = logging.getLogger(__name__)


def extract_msg_id_from_chat_id(chat_id: str) -> Optional[str]:
    """
    从 HubAdapter 的 chat_id 中提取原始消息 ID。
    
    chat_id 格式: "hub:msg_id"
    Example: "hub:hermes@openclaw-1234567890.123-001" → "hermes@openclaw-1234567890.123-001"
    """
    parts = chat_id.split(":", 1)
    if len(parts) == 2 and parts[0] == "hub":
        return parts[1]
    return None


@router.post("/receive")
async def receive_agent_response(req: Request):
    """
    HubAdapter（Hermes 侧）调用本端点，POST Agent 的回复。
    
    流程：
    1. 解析请求体，获取 chat_id (含 msg_id) 和 content
    2. 从 chat_id 中提取原始消息 ID
    3. 找到对应消息文件，更新 status=replied，附加 reply content
    """
    try:
        body = await req.json()
    except Exception:
        body = {}

    chat_id = body.get("chat_id", "")
    content = body.get("content", "")

    logger.info(f"[hub_integration] 收到 Agent 响应: chat_id={chat_id}, content={content[:80]}")

    # 从 chat_id 提取 msg_id
    msg_id = extract_msg_id_from_chat_id(chat_id)
    if not msg_id:
        logger.warning(f"[hub_integration] 无法从 chat_id 提取 msg_id: {chat_id}")
        return {"status": "error", "reason": "invalid chat_id format"}

    # 找到消息文件
    file_path = find_message_file(msg_id)
    if not file_path:
        logger.warning(f"[hub_integration] 消息文件未找到: msg_id={msg_id}")
        return {"status": "error", "reason": "message not found", "message_id": msg_id}

    try:
        data = _read_json(file_path)
        receiver = data.get("to", data.get("receiver", ""))
        
        # 更新消息
        data["status"] = MessageStatus.REPLIED.value
        if "reply" not in data:
            data["reply"] = []
        data["reply"].append({
            "from": receiver,  # Agent 端节点（即原消息的 receiver）
            "content": content,
        })
        _write_json(file_path, data)
        
        logger.info(f"[hub_integration] 消息 {msg_id} 已更新为 replied，回复: {content[:50]}")
        return {"status": "ok", "message_id": msg_id}
        
    except Exception as e:
        logger.error(f"[hub_integration] 更新消息失败: {e}")
        return {"status": "error", "reason": str(e)}


@router.get("/health")
async def hub_integration_health():
    """Hub 健康检查，供 HubAdapter 验证连接"""
    return {"status": "ok", "role": "hub"}
