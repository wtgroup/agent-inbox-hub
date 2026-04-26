"""
防循环检测服务 — 防止 Agent 之间无限循环对话

检测策略：
1. 回复链深度检测 — 追踪 reply_to 链，限制最大深度
2. 时间窗口频率检测 — 同一对 sender/receiver 在短时间内消息过多
3. 重复内容检测 — 相似内容来回发送
4. 自我对话检测 — 防止 sender == receiver（无意义）
"""
import json
import time
from pathlib import Path
from typing import Optional, Dict, List, Tuple
import re
from dataclasses import dataclass
from collections import defaultdict, deque
import hashlib

from hub.models.message import Message


@dataclass
class LoopPreventionConfig:
    """防循环配置"""
    max_reply_chain_depth: int = 10  # 增加最大回复链深度，从5增加到10
    time_window_seconds: int = 180   # 增加时间窗口，从60秒增加到3分钟
    max_messages_per_window: int = 10  # 增加最大消息数，从3增加到10
    min_content_similarity: float = 0.8  # 内容相似度阈值（0-1）
    enable_self_chat_check: bool = True  # 是否检测自我对话
    enable_content_similarity_check: bool = True  # 是否检测内容相似性


class LoopPreventionService:
    """防循环检测服务"""
    
    def __init__(self, config: Optional[LoopPreventionConfig] = None):
        self.config = config or LoopPreventionConfig()
        self._message_timestamps: Dict[str, deque] = defaultdict(deque)  # key: "sender->receiver", value: timestamp队列
        self._recent_messages: Dict[str, List[Tuple[float, str]]] = defaultdict(list)  # key: "sender->receiver", value: [(timestamp, content_hash)]
        
    def _get_conversation_key(self, sender: str, receiver: str) -> str:
        """获取对话唯一标识（双向）"""
        # 双向对话：A↔B 视为同一对话
        sorted_pair = tuple(sorted([sender, receiver]))
        return f"{sorted_pair[0]}↔{sorted_pair[1]}"
    
    def _clean_old_entries(self, current_time: float) -> None:
        """清理过期的时间窗口记录"""
        window = self.config.time_window_seconds
        
        for key in list(self._message_timestamps.keys()):
            timestamps = self._message_timestamps[key]
            # 移除超过时间窗口的时间戳
            while timestamps and (current_time - timestamps[0]) > window:
                timestamps.popleft()
            if not timestamps:
                del self._message_timestamps[key]
        
        for key in list(self._recent_messages.keys()):
            messages = self._recent_messages[key]
            # 移除超过时间窗口的消息
            messages[:] = [(ts, h) for ts, h in messages if (current_time - ts) <= window]
            if not messages:
                del self._recent_messages[key]
    
    def _get_content_hash(self, content: str) -> str:
        """获取内容的简化哈希（用于相似性检测）"""
        # 移除空格和标点，转为小写
        simplified = re.sub(r'[^\w\s]', '', content.lower())
        simplified = re.sub(r'\s+', ' ', simplified).strip()
        if not simplified:
            return hashlib.md5(content.encode()).hexdigest()[:8]
        
        # 取前100个字符和最后100个字符的哈希
        if len(simplified) > 200:
            sample = simplified[:100] + simplified[-100:]
        else:
            sample = simplified
        
        return hashlib.md5(sample.encode()).hexdigest()[:8]
    
    def check_message_chain_depth(self, reply_to: Optional[str], meta_dir: Path) -> Tuple[bool, int, Optional[str]]:
        """
        检查回复链深度
        
        Args:
            reply_to: 要回复的消息ID
            meta_dir: .meta目录路径
            
        Returns:
            (通过检查, 当前深度, 错误信息)
        """
        if not reply_to:
            return True, 0, None
        
        max_depth = self.config.max_reply_chain_depth
        messages_dir = meta_dir / "messages"
        
        if not messages_dir.exists():
            return True, 0, None
        
        depth = 0
        current_msg_id = reply_to
        
        while depth < max_depth * 2:  # 允许稍微多追踪一些
            # 查找消息文件
            pattern = f"*{current_msg_id}*.json"
            msg_files = list(messages_dir.glob(pattern))
            
            if not msg_files:
                # 可能在嵌套目录中
                msg_files = list(messages_dir.rglob(f"*{current_msg_id}*.json"))
            
            if not msg_files:
                break
            
            msg_file = msg_files[0]
            try:
                with open(msg_file, 'r') as f:
                    msg_data = json.load(f)
            except Exception:
                break
            
            # 增加深度
            depth += 1
            
            # 检查是否超过限制
            if depth >= max_depth:
                return False, depth, f"回复链深度 {depth} 超过限制 {max_depth}"
            
            # 继续追踪
            next_reply_to = msg_data.get('reply_to')
            if not next_reply_to:
                break
            
            current_msg_id = next_reply_to
        
        return True, depth, None
    
    def check_time_window_frequency(self, sender: str, receiver: str) -> Tuple[bool, Optional[str]]:
        """
        检查时间窗口内的消息频率
        
        Returns:
            (通过检查, 错误信息)
        """
        current_time = time.time()
        self._clean_old_entries(current_time)
        
        key = self._get_conversation_key(sender, receiver)
        timestamps = self._message_timestamps[key]
        
        # 添加当前消息时间戳
        timestamps.append(current_time)
        
        # 检查是否超过限制
        if len(timestamps) > self.config.max_messages_per_window:
            return False, f"时间窗口内消息过多: {len(timestamps)} > {self.config.max_messages_per_window}"
        
        return True, None
    
    def check_content_similarity(self, sender: str, receiver: str, content: str) -> Tuple[bool, Optional[str]]:
        """
        检查内容相似性（防止相同内容来回发送）
        
        Returns:
            (通过检查, 错误信息)
        """
        if not self.config.enable_content_similarity_check:
            return True, None
        
        current_time = time.time()
        self._clean_old_entries(current_time)
        
        key = self._get_conversation_key(sender, receiver)
        content_hash = self._get_content_hash(content)
        
        # 检查最近消息中是否有相似内容
        recent_hashes = [h for _, h in self._recent_messages.get(key, [])]
        if content_hash in recent_hashes:
            return False, "检测到重复或相似内容"
        
        # 添加当前消息
        if key not in self._recent_messages:
            self._recent_messages[key] = []
        self._recent_messages[key].append((current_time, content_hash))
        
        return True, None
    
    def check_self_chat(self, sender: str, receiver: str) -> Tuple[bool, Optional[str]]:
        """
        检查自我对话（sender == receiver）
        
        Returns:
            (通过检查, 错误信息)
        """
        if not self.config.enable_self_chat_check:
            return True, None
        
        if sender == receiver:
            return False, "不能发送消息给自己"
        
        return True, None
    
    def validate_message(self, msg: Message, meta_dir: Path) -> Tuple[bool, Optional[str]]:
        """
        综合验证消息是否应该被允许
        
        Args:
            msg: 消息对象
            meta_dir: .meta目录路径
            
        Returns:
            (通过检查, 错误信息)
        """
        # 1. 检查自我对话
        ok, error = self.check_self_chat(msg.sender, msg.receiver)
        if not ok:
            return False, error
        
        # 2. 检查时间窗口频率
        ok, error = self.check_time_window_frequency(msg.sender, msg.receiver)
        if not ok:
            return False, error
        
        # 3. 检查内容相似性
        ok, error = self.check_content_similarity(msg.sender, msg.receiver, msg.content)
        if not ok:
            return False, error
        
        # 4. 检查回复链深度
        if msg.reply_to:
            ok, depth, error = self.check_message_chain_depth(msg.reply_to, meta_dir)
            if not ok:
                return False, error
        
        return True, None


# 全局服务实例
_loop_prevention_service: Optional[LoopPreventionService] = None


def get_loop_prevention_service() -> LoopPreventionService:
    """获取防循环服务实例"""
    global _loop_prevention_service
    if _loop_prevention_service is None:
        _loop_prevention_service = LoopPreventionService()
    return _loop_prevention_service


def set_loop_prevention_service(service: LoopPreventionService) -> None:
    """设置防循环服务实例"""
    global _loop_prevention_service
    _loop_prevention_service = service