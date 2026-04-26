import time
from datetime import datetime, timedelta
from typing import Dict, Any, Optional, List
from collections import defaultdict
import threading

from .session import Session


class RateLimiter:
    """节点级限流管理器"""
    
    def __init__(self):
        # 节点级别的限流状态
        self.node_concurrency: Dict[str, int] = defaultdict(int)  # 节点名 -> 当前并发会话数
        self.node_last_message: Dict[str, List[datetime]] = defaultdict(list)  # 节点名 -> 最近消息时间列表
        
        # 会话追踪
        self.active_sessions: Dict[str, Session] = {}  # session_id -> Session
        
        # 配置参数（可在运行时调整）
        self.max_concurrent_per_node = 3      # 每个节点最大并发数
        self.min_interval_seconds = 30        # 最小间隔时间（秒）
        self.max_messages_per_interval = 5    # 间隔内最大消息数
        self.session_timeout_hours = 1        # 会话超时时间（小时）
        
        # 锁，确保线程安全
        self.lock = threading.RLock()
        
        # 自动清理线程
        self._cleanup_thread = None
        self._running = True
        self._start_cleanup_thread()
    
    def _start_cleanup_thread(self):
        """启动自动清理线程"""
        def cleanup_loop():
            while self._running:
                try:
                    time.sleep(60)  # 每分钟清理一次
                    with self.lock:
                        self._cleanup_old_sessions()
                except Exception as e:
                    print(f"RateLimiter cleanup error: {e}")
        
        self._cleanup_thread = threading.Thread(target=cleanup_loop, daemon=True)
        self._cleanup_thread.start()
    
    def stop(self):
        """停止限流器"""
        self._running = False
        if self._cleanup_thread:
            self._cleanup_thread.join(timeout=5)
    
    def _cleanup_old_sessions(self):
        """清理超时或完成的会话"""
        now = datetime.now()
        timeout_threshold = now - timedelta(hours=self.session_timeout_hours)
        
        sessions_to_remove = []
        
        for session_id, session in self.active_sessions.items():
            # 清理超时会话
            if session.updated_at < timeout_threshold and session.status == "active":
                session.mark_failed("timeout")
                sessions_to_remove.append(session_id)
            
            # 清理已完成/失败的会话
            elif session.status in ["completed", "failed"]:
                # 延迟清理，保留一段时间以便查询
                if session.updated_at < now - timedelta(minutes=5):
                    sessions_to_remove.append(session_id)
        
        # 移除过期会话并更新节点并发计数
        for session_id in sessions_to_remove:
            session = self.active_sessions.pop(session_id)
            self.node_concurrency[session.receiver] -= 1
            
            # 清理节点消息历史
            self._cleanup_node_message_history(session.receiver)
    
    def _cleanup_node_message_history(self, node_name: str):
        """清理节点的旧消息记录"""
        cutoff_time = datetime.now() - timedelta(seconds=self.min_interval_seconds)
        self.node_last_message[node_name] = [
            ts for ts in self.node_last_message[node_name]
            if ts > cutoff_time
        ]
    
    def can_send_to_node(self, receiver: str, sender: str = None) -> tuple[bool, str]:
        """
        检查是否可以发送消息到指定节点
        
        Returns:
            tuple[bool, str]: (是否允许, 错误信息)
        """
        with self.lock:
            # 1. 检查并发限制
            current_concurrent = self.node_concurrency.get(receiver, 0)
            if current_concurrent >= self.max_concurrent_per_node:
                return False, f"节点 {receiver} 已达到最大并发数 ({self.max_concurrent_per_node})"
            
            # 2. 检查消息频率限制
            recent_messages = self.node_last_message.get(receiver, [])
            cutoff_time = datetime.now() - timedelta(seconds=self.min_interval_seconds)
            
            # 统计时间窗口内的消息数量
            recent_count = len([ts for ts in recent_messages if ts > cutoff_time])
            if recent_count >= self.max_messages_per_interval:
                return False, f"节点 {receiver} 在 {self.min_interval_seconds} 秒内已接收 {recent_count} 条消息，超过限制 {self.max_messages_per_interval}"
            
            return True, ""
    
    def start_session(self, session: Session) -> tuple[bool, str]:
        """
        开始新会话
        
        Returns:
            tuple[bool, str]: (是否成功, 错误信息)
        """
        with self.lock:
            # 检查限流规则
            allowed, error = self.can_send_to_node(session.receiver, session.sender)
            if not allowed:
                return False, error
            
            # 记录消息时间
            now = datetime.now()
            self.node_last_message[session.receiver].append(now)
            
            # 增加节点并发计数
            self.node_concurrency[session.receiver] += 1
            
            # 存储会话
            self.active_sessions[session.session_id] = session
            
            return True, ""
    
    def update_session(self, session_id: str, new_content: str = None) -> Optional[Session]:
        """更新会话（用于继续现有会话）"""
        with self.lock:
            if session_id not in self.active_sessions:
                return None
            
            session = self.active_sessions[session_id]
            
            # 更新消息
            if new_content:
                session.add_message("user", new_content)
            else:
                session.updated_at = datetime.now()
            
            # 检查是否超过最大轮次
            if session.turn_count >= session.max_turns:
                session.mark_completed()
                self.node_concurrency[session.receiver] -= 1
            
            return session
    
    def get_session(self, session_id: str) -> Optional[Session]:
        """获取会话"""
        with self.lock:
            return self.active_sessions.get(session_id)
    
    def get_sessions_by_node(self, node_name: str) -> List[Session]:
        """获取节点相关的所有会话"""
        with self.lock:
            return [
                session for session in self.active_sessions.values()
                if session.sender == node_name or session.receiver == node_name
            ]
    
    def get_all_sessions(self) -> List[Dict]:
        """获取所有会话信息"""
        with self.lock:
            return [session.to_dict() for session in self.active_sessions.values()]
    
    def terminate_session(self, session_id: str, reason: str = "admin_terminated") -> bool:
        """终止会话"""
        with self.lock:
            if session_id not in self.active_sessions:
                return False
            
            session = self.active_sessions.pop(session_id)
            session.mark_failed(reason)
            
            # 减少节点并发计数
            self.node_concurrency[session.receiver] -= 1
            
            return True
    
    def get_stats(self) -> Dict[str, Any]:
        """获取限流器统计信息"""
        with self.lock:
            total_sessions = len(self.active_sessions)
            active_count = len([s for s in self.active_sessions.values() if s.status == "active"])
            completed_count = len([s for s in self.active_sessions.values() if s.status == "completed"])
            failed_count = len([s for s in self.active_sessions.values() if s.status == "failed"])
            
            node_stats = {}
            for node_name in set(list(self.node_concurrency.keys()) + list(self.node_last_message.keys())):
                concurrent = self.node_concurrency.get(node_name, 0)
                recent_msgs = len(self.node_last_message.get(node_name, []))
                
                # 计算每秒请求数（最近30秒）
                cutoff = datetime.now() - timedelta(seconds=30)
                recent_30s = len([ts for ts in self.node_last_message.get(node_name, []) if ts > cutoff])
                
                node_stats[node_name] = {
                    "concurrent_sessions": concurrent,
                    "recent_messages_total": recent_msgs,
                    "messages_per_30s": recent_30s
                }
            
            return {
                "total_sessions": total_sessions,
                "active_sessions": active_count,
                "completed_sessions": completed_count,
                "failed_sessions": failed_count,
                "node_stats": node_stats,
                "config": {
                    "max_concurrent_per_node": self.max_concurrent_per_node,
                    "min_interval_seconds": self.min_interval_seconds,
                    "max_messages_per_interval": self.max_messages_per_interval,
                    "session_timeout_hours": self.session_timeout_hours
                }
            }
    
    def update_config(
        self,
        max_concurrent_per_node: Optional[int] = None,
        min_interval_seconds: Optional[int] = None,
        max_messages_per_interval: Optional[int] = None,
        session_timeout_hours: Optional[int] = None
    ) -> Dict[str, Any]:
        """更新限流配置"""
        with self.lock:
            old_config = {
                "max_concurrent_per_node": self.max_concurrent_per_node,
                "min_interval_seconds": self.min_interval_seconds,
                "max_messages_per_interval": self.max_messages_per_interval,
                "session_timeout_hours": self.session_timeout_hours
            }
            
            if max_concurrent_per_node is not None:
                self.max_concurrent_per_node = max_concurrent_per_node
            if min_interval_seconds is not None:
                self.min_interval_seconds = min_interval_seconds
            if max_messages_per_interval is not None:
                self.max_messages_per_interval = max_messages_per_interval
            if session_timeout_hours is not None:
                self.session_timeout_hours = session_timeout_hours
            
            return {
                "old_config": old_config,
                "new_config": {
                    "max_concurrent_per_node": self.max_concurrent_per_node,
                    "min_interval_seconds": self.min_interval_seconds,
                    "max_messages_per_interval": self.max_messages_per_interval,
                    "session_timeout_hours": self.session_timeout_hours
                }
            }