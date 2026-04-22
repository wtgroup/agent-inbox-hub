"""
会话模型 — v3 按会话存储
会话 ID = "{from}@{to}"（字母序排列）
每个会话一个目录，消息为独立文件
"""
from __future__ import annotations
from pydantic import BaseModel, Field
from typing import Optional, List
import time
import re


class Session(BaseModel):
    """会话元信息（存于会话目录的 .session.json）"""
    session_id: str                         # 格式：{from}@{to}，字母序小在前
    participants: List[str]                 # 参与者列表
    created_at: float = Field(default_factory=time.time)
    updated_at: float = Field(default_factory=time.time)

    @staticmethod
    def make_session_id(a: str, b: str) -> str:
        """生成会话 ID，两账号字母序排列"""
        if a == b:
            raise ValueError("Cannot create session with same participant")
        return "@".join(sorted([a, b]))

    @staticmethod
    def validate_session_id(session_id: str) -> bool:
        """验证 session_id 格式：两个账号 @ 分隔"""
        parts = session_id.split("@")
        if len(parts) != 2:
            return False
        a, b = parts
        # 字母序检查（可选）
        return bool(re.match(r"^[a-z][a-z0-9]*$", a)) and bool(re.match(r"^[a-z][a-z0-9]*$", b))
