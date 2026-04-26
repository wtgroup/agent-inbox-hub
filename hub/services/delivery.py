"""
消息投递服务 — Hub 单向投递模式

注意：根据陛下的指示，废弃 /receive 接口，避免机器人之间无休止互相聊天。
所有消息只通过 /inbox/send 一个入口，由 Hub 单向投递到目标节点。
响应结果应通过其他机制（如文件、数据库）传递，而不是通过消息循环。

Hub → Hermes: POST http://hermes:8644/webhooks/{route}
  消息内容在 body，Agent 处理但不通过 Hub 返回响应

重要：Hermes HubAdapter 的 /receive 接口已废弃，避免循环
"""
from __future__ import annotations
import asyncio, time, httpx
from typing import Optional
import logging

from hub.models.message import Message, MessageStatus
from hub.models.session import Session
from hub.storage.session_storage import write_message, update_message_status
from hub.services.response_extractor import ResponseExtractor
from hub.utils.trace import set_trace_id, get_trace_id, TraceIdLoggerAdapter

logger = logging.getLogger(__name__)
_delivery_logger: TraceIdLoggerAdapter | None = None


def set_delivery_logger(log) -> None:
    global _delivery_logger
    _delivery_logger = TraceIdLoggerAdapter(log, {})

_nodes_registry_getter = None


def set_nodes_registry_getter(fn) -> None:
    global _nodes_registry_getter
    _nodes_registry_getter = fn


def _get_nodes() -> dict:
    if _nodes_registry_getter is None:
        return {}
    return {n["name"]: n for n in _nodes_registry_getter().list_all()}


def _log():
    return _delivery_logger or logger


class DeliveryService:
    """
    投递服务：Hub 单向投递模式（避免机器人之间循环）

    Hub 发消息时 POST 到目标 Agent 的 webhook 端点。
    Agent 处理后不通过 Hub 返回响应，避免无休止互相聊天。

    投递参数（来自节点注册时的 chat_endpoint）：
      http://hermes_ip:8644/webhooks/{route_name}

    注意：不再包含 hub_url 和 msg_id 在 deliver_extra 中，
    因为 Hermes HubAdapter 的 /receive 接口已废弃。
    """

    def __init__(self, config: dict):
        self.config = config
        self.extractor = ResponseExtractor(
            config.get("agent_response_fields",
                       ["reply", "text", "content", "result", "message"])
        )
        self._retry_delays = config.get("delivery", {}).get(
            "retry_delay_seconds", [5, 15, 60]
        )
        self._timeout = config.get("delivery", {}).get("agent_chat_timeout", 60)
        # Hub 自身的 URL，供 Hermes POST 响应回来
        self.message_endpoint = config.get("hub", {}).get("message_endpoint", "http://localhost:8080/inbox/send")

    def get_node(self, name: str) -> Optional[dict]:
        return _get_nodes().get(name)

    async def deliver(self, msg: Message) -> Optional[str]:
        """
        单向投递消息到目标 Agent 的 Webhook。

        流程：
        1. 查询节点 registry，找到 webhook URL
        2. POST 消息到 Agent 端点
        3. Agent 处理但不通过 Hub 返回响应

        注意：本方法只负责单向投递，不等待响应，不期望回调。
        响应结果应通过其他机制（如文件、数据库）传递。
        """
        target = self.get_node(msg.receiver)
        if not target:
            _log().error(f"[delivery] 节点 {msg.receiver} 未注册")
            update_message_status(
                Session.make_session_id(msg.sender, msg.receiver),
                msg.id,
                MessageStatus.ERROR,
                {"error": f"Node not registered: {msg.receiver}"},
            )
            return None

        webhook_url = target.get("chat_endpoint", "")
        if not webhook_url:
            _log().error(f"[delivery] chat_endpoint is None")
            update_message_status(
                Session.make_session_id(msg.sender, msg.receiver),
                msg.id,
                MessageStatus.ERROR,
                {"error": f"Node {msg.receiver} has no chat_endpoint"},
            )
            return None

        # 根据节点类型构建不同格式的 payload
        node_type = target.get("type", "hermes")
        if node_type == "openclaw":
            # openclaw 期望: token, from, text
            payload = {
                "token": target.get("secret", ""),
                "from": msg.sender,
                "text": msg.content,
            }
        else:
            # hermes / 默认格式 — 单向投递，不包含回调参数
            payload = {
                "content" : msg.content,             # To Hermes agent 消息内容
                "reply_to": msg.reply_to,
                "sender"  : msg.sender,              # 消息发送者
                "receiver": msg.receiver,
                "callback": self.message_endpoint,   # 回调 URL"
            }
        _log().info(f"[delivery] payload for {msg.receiver}: {payload}")

        # Hermes 处理消息，但不通过 Hub 返回响应（避免机器人循环）
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.post(
                    webhook_url,
                    json=payload,
                    headers={"Content-Type": "application/json"},
                )
                if resp.status_code in (200, 202, 204):
                    update_message_status(
                        Session.make_session_id(msg.sender, msg.receiver),
                        msg.id,
                        MessageStatus.PENDING,
                        {
                            "delivered_at": time.time(),
                            "http_status": resp.status_code,
                            "http_response": resp.text[:200],
                        },
                    )
                    _log().info(
                        f"[delivery] 消息 {msg.id} 已单向投递到 {msg.receiver} "
                        f"{webhook_url}（不等待响应，避免循环）"
                    )
                    return None  # 单向投递完成
                else:
                    _log().error(
                        f"[delivery] {msg.receiver} 返回 {resp.status_code}: {resp.text[:200]}"
                    )
                    await self._retry_deliver(msg, target, attempt=1)
                    return None

        except httpx.ConnectError as e:
            _log().error(f"[delivery] 连接 {msg.receiver} 失败: {e}")
            await self._retry_deliver(msg, target, attempt=1)
            return None
        except Exception as e:
            _log().error(f"[delivery] 投递异常: {e}")
            update_message_status(
                Session.make_session_id(msg.sender, msg.receiver),
                msg.id,
                MessageStatus.ERROR,
                {"error": str(e)},
            )
            return None

    async def _retry_deliver(
        self, msg: Message, target: dict, attempt: int
    ) -> None:
        """指数退避重试"""
        if attempt > len(self._retry_delays):
            update_message_status(
                Session.make_session_id(msg.sender, msg.receiver),
                msg.id,
                MessageStatus.ERROR,
                {"error": f"All {attempt-1} retries failed"},
            )
            return

        delay = self._retry_delays[attempt - 1]
        _log().info(f"[delivery] 等待 {delay}s 后重试投递 {msg.id} (attempt {attempt})")
        await asyncio.sleep(delay)

        webhook_url = target.get("chat_endpoint", "")
        node_type = target.get("type", "hermes")
        if node_type == "openclaw":
            payload = {
                "token": target.get("secret", ""),
                "from": msg.sender,
                "text": msg.content,
            }
        else:
            payload = {
                "content": msg.content,
                "hub_url": self._hub_url,
                "msg_id": msg.id,
                "sender": msg.sender,
                "receiver": msg.receiver,
            }

        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.post(
                    webhook_url,
                    json=payload,
                    headers={"Content-Type": "application/json"},
                )
                if resp.status_code in (200, 202, 204):
                    update_message_status(
                        Session.make_session_id(msg.sender, msg.receiver),
                        msg.id,
                        MessageStatus.PENDING,
                        {"delivered_at": time.time()},
                    )
                    return
                else:
                    _log().error(f"[delivery] 重试 {attempt} 返回 {resp.status_code}: {resp.text[:200]}")
        except Exception as e:
            _log().error(f"[delivery] 重试 {attempt} 异常: {e}")

        await self._retry_deliver(msg, target, attempt + 1)
