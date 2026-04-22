"""
消息模型 — v3 简化格式
每条消息单独一个文件，文件名即 ID
格式：{发送方}@{接收方}-{timestamp}-{seq:03d}.json
"""
from __future__ import annotations
from pydantic import BaseModel, Field, model_validator
from typing import Optional, Any
from enum import Enum
import time
import re


class MessageStatus(str, Enum):
    PENDING = "pending"
    DELIVERED = "delivered"
    REPLIED = "replied"
    EXPIRED = "expired"
    ERROR = "error"


class Message(BaseModel):
    model_config = {"populate_by_name": True}

    id: str = ""
    sender: str = ""
    receiver: str = ""
    content: str = ""
    reply_to: Optional[str] = None
    status: MessageStatus = MessageStatus.PENDING
    created_at: float = Field(default_factory=time.time)
    delivered_at: Optional[float] = None
    replied_at: Optional[float] = None
    error: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def _unwrap_from_to(cls, values: dict[str, Any]) -> dict[str, Any]:
        if isinstance(values, dict):
            if "from" in values:
                values["sender"] = values.pop("from")
            if "to" in values:
                values["receiver"] = values.pop("to")
        return values

    def to_dict(self) -> dict[str, Any]:
        """输出时序列化为 from/to"""
        return {
            "id": self.id,
            "from": self.sender,
            "to": self.receiver,
            "content": self.content,
            "reply_to": self.reply_to,
            "status": self.status.value,
            "created_at": self.created_at,
            "delivered_at": self.delivered_at,
            "replied_at": self.replied_at,
            "error": self.error,
        }

    @staticmethod
    def generate_id(sender: str, receiver: str, seq: int) -> str:
        """生成消息 ID：{发送方}@{接收方}-{timestamp}-{seq:03d}"""
        ts = int(time.time() * 1000)
        return f"{sender}@{receiver}-{ts}-{seq:03d}"

    @staticmethod
    def validate_account_name(name: str) -> bool:
        """账号名只能小写字母+数字，首字母必须是字母"""
        return bool(re.match(r"^[a-z][a-z0-9]*$", name))
