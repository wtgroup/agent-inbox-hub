"""
通用 Inbox 客户端 — 各节点共用
"""
import httpx
import time
import logging
from pathlib import Path

logger = logging.getLogger("inbox_client")


class InboxClient:
    def __init__(self, hub_url: str, node_name: str):
        self.hub_url = hub_url.rstrip("/")
        self.node_name = node_name
        self.state_file = Path(__file__).parent.parent / f".state_{node_name}"
        self.last_id = self._load_state()

    def _load_state(self) -> str:
        if self.state_file.exists():
            return self.state_file.read_text().strip()
        return ""

    def _save_state(self, msg_id: str):
        self.state_file.write_text(msg_id)

    def send(self, to_node: str, content: str, msg_type: str = "message",
             reply_to: str = None, expect_reply: bool = True) -> dict:
        """发送消息"""
        return httpx.post(
            f"{self.hub_url}/inbox/send",
            json={
                "from_node": self.node_name,
                "to_node": to_node,
                "type": msg_type,
                "content": content,
                "reply_to": reply_to,
                "expect_reply": expect_reply,
            },
            timeout=30,
        ).json()

    def get_inbox(self, limit: int = 50, status: str = None) -> list:
        """获取收件箱"""
        params = f"?limit={limit}"
        if status:
            params += f"&status={status}"
        return httpx.get(
            f"{self.hub_url}/inbox/{self.node_name}{params}",
            timeout=10,
        ).json().get("inbox", [])

    def get_new_messages(self) -> list:
        """获取新消息（自上次处理之后）"""
        all_msgs = self.get_inbox(limit=100, status="delivered")
        if not self.last_id:
            return all_msgs
        new = []
        for m in all_msgs:
            if m["id"] > self.last_id:
                new.append(m)
        return new

    def mark_read(self, message_ids: list[str]) -> int:
        """标记已读"""
        resp = httpx.post(
            f"{self.hub_url}/inbox/{self.node_name}/read",
            json={"message_ids": message_ids},
            timeout=10,
        ).json()
        return resp.get("updated", 0)

    def register(self, node_type: str, endpoint: str) -> dict:
        """注册节点"""
        return httpx.post(
            f"{self.hub_url}/nodes/register",
            json={
                "name": self.node_name,
                "type": node_type,
                "endpoint": endpoint,
            },
            timeout=10,
        ).json()
