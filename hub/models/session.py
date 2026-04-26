from datetime import datetime
from typing import Optional, Dict, Any
import uuid
import json


class Session:
    """会话管理类，用于跟踪消息交互会话"""
    
    def __init__(
        self,
        sender: str,
        receiver: str,
        content: str,
        session_id: Optional[str] = None,
        max_turns: int = 10,
        requires_response: bool = False
    ):
        self.session_id = session_id or self._generate_session_id(sender, receiver)
        self.sender = sender
        self.receiver = receiver
        self.content = content
        self.turn_count = 1  # 当前会话的第一轮
        self.max_turns = max_turns
        self.requires_response = requires_response
        self.created_at = datetime.now()
        self.updated_at = self.created_at
        self.status = "active"  # active/completed/failed/timeout
        self.message_history: list[Dict[str, Any]] = [
            {
                "role": "user",
                "content": content,
                "timestamp": self.created_at.isoformat(),
                "turn": 1
            }
        ]
    
    def _generate_session_id(self, sender: str, receiver: str) -> str:
        """生成唯一的会话ID"""
        timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
        random_suffix = str(uuid.uuid4())[:8]
        return f"{sender}_{receiver}_{timestamp}_{random_suffix}"
    
    def add_message(self, role: str, content: str) -> None:
        """添加消息到会话历史"""
        self.turn_count += 1
        self.updated_at = datetime.now()
        
        # 检查是否超过最大轮次
        if self.turn_count >= self.max_turns:
            self.status = "completed"
        
        self.message_history.append({
            "role": role,
            "content": content,
            "timestamp": self.updated_at.isoformat(),
            "turn": self.turn_count
        })
    
    def mark_completed(self) -> None:
        """标记会话完成"""
        self.status = "completed"
        self.updated_at = datetime.now()
    
    def mark_failed(self, reason: str) -> None:
        """标记会话失败"""
        self.status = "failed"
        self.updated_at = datetime.now()
        self.message_history.append({
            "role": "system",
            "content": f"会话失败: {reason}",
            "timestamp": self.updated_at.isoformat(),
            "turn": self.turn_count
        })
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典格式"""
        return {
            "session_id": self.session_id,
            "sender": self.sender,
            "receiver": self.receiver,
            "turn_count": self.turn_count,
            "max_turns": self.max_turns,
            "requires_response": self.requires_response,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "status": self.status,
            "message_count": len(self.message_history)
        }
    
    def to_json(self) -> str:
        """转换为JSON字符串"""
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2)
    
    @staticmethod
    def make_session_id(sender: str, receiver: str) -> str:
        """生成会话ID格式：sender@receiver"""
        return f"{sender}@{receiver}"