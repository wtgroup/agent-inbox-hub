"""
响应字段提取器 — 适配不同 Agent 的响应格式
"""
from typing import Any, Optional


class ResponseExtractor:
    def __init__(self, fields: list[str] | None = None):
        # 默认优先级
        self.fields = fields or ["reply", "text", "content", "result", "message"]

    def extract(self, response: dict) -> Optional[str]:
        """按优先级尝试提取第一个非空字段值"""
        for field in self.fields:
            if field in response:
                val = response[field]
                if val is not None and str(val).strip():
                    return str(val)
        return None

    def add_field(self, field: str) -> None:
        """动态追加字段（不影响配置）"""
        if field not in self.fields:
            self.fields.append(field)
