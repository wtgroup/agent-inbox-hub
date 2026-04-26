from typing import Dict, Any, Optional, List
import logging
from datetime import datetime

from hub.models.session import Session
from hub.models.rate_limiter import RateLimiter


class SessionManager:
    """会话管理器，处理所有会话相关的操作"""
    
    def __init__(self):
        self.rate_limiter = RateLimiter()
        self.logger = logging.getLogger("hub.services.session")
    
    def create_session(
        self,
        sender: str,
        receiver: str,
        content: str,
        session_id: Optional[str] = None,
        max_turns: int = 10,
        requires_response: bool = False
    ) -> tuple[Optional[Session], str]:
        """
        创建新会话
        
        Returns:
            tuple[Optional[Session], str]: (会话对象, 错误信息)
        """
        try:
            # 创建会话对象
            session = Session(
                sender=sender,
                receiver=receiver,
                content=content,
                session_id=session_id,
                max_turns=max_turns,
                requires_response=requires_response
            )
            
            # 应用限流规则
            allowed, error = self.rate_limiter.start_session(session)
            if not allowed:
                return None, error
            
            self.logger.info(f"创建会话 {session.session_id}: {sender} -> {receiver} (轮次限制: {max_turns})")
            return session, ""
            
        except Exception as e:
            self.logger.error(f"创建会话失败: {e}", exc_info=True)
            return None, str(e)
    
    def continue_session(
        self,
        session_id: str,
        content: str
    ) -> tuple[Optional[Session], str]:
        """
        继续现有会话
        
        Returns:
            tuple[Optional[Session], str]: (更新的会话对象, 错误信息)
        """
        try:
            session = self.rate_limiter.update_session(session_id, content)
            if not session:
                return None, f"会话 {session_id} 不存在或已结束"
            
            self.logger.info(f"继续会话 {session_id}: 轮次 {session.turn_count}/{session.max_turns}")
            return session, ""
            
        except Exception as e:
            self.logger.error(f"继续会话失败: {e}", exc_info=True)
            return None, str(e)
    
    def get_session(self, session_id: str) -> Optional[Dict[str, Any]]:
        """获取会话详情"""
        session = self.rate_limiter.get_session(session_id)
        if not session:
            return None
        
        result = session.to_dict()
        
        # 添加额外信息
        result["is_active"] = session.status == "active"
        result["has_reached_limit"] = session.turn_count >= session.max_turns
        result["remaining_turns"] = max(0, session.max_turns - session.turn_count)
        
        return result
    
    def list_sessions(
        self,
        node_name: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = 100
    ) -> List[Dict[str, Any]]:
        """列出会话"""
        sessions = self.rate_limiter.get_all_sessions()
        
        # 应用过滤器
        filtered = sessions
        if node_name:
            filtered = [s for s in filtered if s["sender"] == node_name or s["receiver"] == node_name]
        if status:
            filtered = [s for s in filtered if s["status"] == status]
        
        # 按更新时间倒序排序
        filtered.sort(key=lambda s: s["updated_at"], reverse=True)
        
        return filtered[:limit]
    
    def terminate_session(self, session_id: str, reason: str = "admin_terminated") -> tuple[bool, str]:
        """终止会话"""
        try:
            success = self.rate_limiter.terminate_session(session_id, reason)
            if success:
                self.logger.info(f"终止会话 {session_id}: {reason}")
                return True, f"会话 {session_id} 已终止"
            else:
                return False, f"会话 {session_id} 不存在"
                
        except Exception as e:
            self.logger.error(f"终止会话失败: {e}", exc_info=True)
            return False, str(e)
    
    def get_node_sessions(self, node_name: str) -> Dict[str, Any]:
        """获取节点的会话统计"""
        sessions = self.rate_limiter.get_sessions_by_node(node_name)
        
        # 统计
        total = len(sessions)
        active = len([s for s in sessions if s.status == "active"])
        completed = len([s for s in sessions if s.status == "completed"])
        failed = len([s for s in sessions if s.status == "failed"])
        
        # 并发数（当前活跃中接收方是该节点的）
        concurrent = len([s for s in sessions if s.receiver == node_name and s.status == "active"])
        
        return {
            "node_name": node_name,
            "total_sessions": total,
            "active_sessions": active,
            "completed_sessions": completed,
            "failed_sessions": failed,
            "current_concurrency": concurrent,
            "sessions": [s.to_dict() for s in sessions[:10]]  # 只返回最近10个
        }
    
    def get_stats(self) -> Dict[str, Any]:
        """获取会话统计信息"""
        return self.rate_limiter.get_stats()
    
    def update_rate_limit_config(
        self,
        max_concurrent_per_node: Optional[int] = None,
        min_interval_seconds: Optional[int] = None,
        max_messages_per_interval: Optional[int] = None,
        session_timeout_hours: Optional[int] = None
    ) -> Dict[str, Any]:
        """更新限流配置"""
        return self.rate_limiter.update_config(
            max_concurrent_per_node=max_concurrent_per_node,
            min_interval_seconds=min_interval_seconds,
            max_messages_per_interval=max_messages_per_interval,
            session_timeout_hours=session_timeout_hours
        )
    
    def cleanup_old_sessions(self) -> Dict[str, Any]:
        """手动清理过期会话"""
        # 限流器会自动清理，这里只返回清理结果
        stats = self.get_stats()
        return {
            "cleaned_at": datetime.now().isoformat(),
            "stats": stats
        }


# 全局会话管理器实例
_session_manager: Optional[SessionManager] = None


def get_session_manager() -> SessionManager:
    """获取会话管理器实例（单例）"""
    global _session_manager
    if _session_manager is None:
        _session_manager = SessionManager()
    return _session_manager


def shutdown_session_manager() -> None:
    """关闭会话管理器"""
    global _session_manager
    if _session_manager:
        _session_manager.rate_limiter.stop()
        _session_manager = None