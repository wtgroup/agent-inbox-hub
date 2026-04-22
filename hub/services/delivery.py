"""
消息投递服务 — Hub 透传 Hermes Webhook 模式

Hub → Hermes: POST http://hermes:8644/webhooks/{route}
  消息内容在 body，Hub URL 在 deliver_extra 中让 Hermes POST 响应回来

Hermes → Hub: HubAdapter POST http://hub:8081/receive
  Hub 收到后更新消息状态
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
    投递服务：Hub 透传模式

    Hub 发消息时 POST 到目标 Agent 的 Hermes webhook 端点，
    Hermes 处理后通过 HubAdapter POST 响应回 Hub /receive。

    投递参数（来自节点注册时的 chat_endpoint）：
      http://hermes_ip:8644/webhooks/{route_name}

    deliver_extra（POST body 中携带，供 Hermes 渲染）：
      {
        "hub_url": "http://hub_ip:8081",
        "msg_id": "hermes@openclaw-xxx-001.json"
      }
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
        self._hub_url = config.get("hub", {}).get("url", "http://localhost:8080")

    def get_node(self, name: str) -> Optional[dict]:
        return _get_nodes().get(name)

    async def deliver(self, msg: Message) -> Optional[str]:
        """
        投递消息到目标 Agent 的 Hermes Webhook。

        流程：
        1. 查询节点 registry，找到 Hermes webhook URL
        2. POST 到 Hermes /webhooks/{route}
        3. Hermes 触发 Agent，HubAdapter POST 响应回 Hub /receive
        4. Hub /receive 端点更新消息状态为 delivered + 附加回复

        注意：本方法只负责 POST 消息，不等待响应。
        响应由 Hub /receive 端点异步接收。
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

        # 构建 POST body（Hermes webhook 会用 payload 渲染 prompt）
        payload = {
            "content": msg.content,
            "hub_url": self._hub_url,
            "msg_id": msg.id,
            "sender": msg.sender,
            "receiver": msg.receiver,
        }

        # Hermes 会查找 route 对应的 deliver=hub 配置，
        # 然后用 deliver_extra 中的 hub_url POST 响应回来
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.post(
                    webhook_url,
                    json=payload,
                    headers={"Content-Type": "application/json"},
                )
                if resp.status_code in (200, 202):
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
                        f"[delivery] 消息 {msg.id} 已 POST 到 {msg.receiver} "
                        f"{webhook_url}，等待 HubAdapter 回调"
                    )
                    return None  # 响应由 /receive 端点处理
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
                if resp.status_code in (200, 202):
                    update_message_status(
                        Session.make_session_id(msg.sender, msg.receiver),
                        msg.id,
                        MessageStatus.PENDING,
                        {"delivered_at": time.time()},
                    )
                    return
                else:
                    _log().error(f"[delivery] 重试 {attempt} 返回 {resp.status_code}")
        except Exception as e:
            _log().error(f"[delivery] 重试 {attempt} 异常: {e}")

        await self._retry_deliver(msg, target, attempt + 1)
