from typing import Optional, Dict, Any
from fastapi import APIRouter, HTTPException, Query, Body
import logging

from hub.services.session import get_session_manager


router = APIRouter(prefix="/sessions", tags=["sessions"])
logger = logging.getLogger("hub.routers.sessions")


@router.post("/send")
async def send_message_with_session(
    session_id: Optional[str] = Body(None, description="可选，继续现有会话"),
    sender: str = Body(..., description="发送方节点名"),
    receiver: str = Body(..., description="接收方节点名"),
    content: str = Body(..., description="消息内容"),
    max_turns: int = Body(10, description="最大轮次限制", ge=1, le=100),
    requires_response: bool = Body(False, description="是否需要通过 Hub 返回响应")
) -> Dict[str, Any]:
    """
    发送消息（支持会话管理）
    
    如果提供 session_id，则继续现有会话；否则创建新会话。
    自动应用限流规则。
    """
    session_manager = get_session_manager()
    
    try:
        if session_id:
            # 继续现有会话
            session, error = session_manager.continue_session(session_id, content)
            if not session:
                raise HTTPException(status_code=404, detail=error)
            
            result = {
                "success": True,
                "session_id": session.session_id,
                "action": "continued",
                "turn_count": session.turn_count,
                "max_turns": session.max_turns,
                "remaining_turns": max(0, session.max_turns - session.turn_count),
                "status": session.status,
                "message": f"会话已继续，当前轮次 {session.turn_count}/{session.max_turns}"
            }
        else:
            # 创建新会话
            session, error = session_manager.create_session(
                sender=sender,
                receiver=receiver,
                content=content,
                max_turns=max_turns,
                requires_response=requires_response
            )
            if not session:
                raise HTTPException(status_code=429, detail=error)  # 限流错误
            
            result = {
                "success": True,
                "session_id": session.session_id,
                "action": "created",
                "turn_count": 1,
                "max_turns": session.max_turns,
                "remaining_turns": session.max_turns - 1,
                "status": session.status,
                "message": f"新会话已创建，轮次限制 {session.max_turns}"
            }
        
        logger.info(f"发送消息成功: {result}")
        return result
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"发送消息失败: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/")
async def list_sessions(
    node_name: Optional[str] = Query(None, description="按节点名过滤"),
    status: Optional[str] = Query(None, description="按状态过滤", regex="^(active|completed|failed)$"),
    limit: int = Query(50, description="返回数量限制", ge=1, le=200)
) -> Dict[str, Any]:
    """列出所有会话"""
    session_manager = get_session_manager()
    
    try:
        sessions = session_manager.list_sessions(
            node_name=node_name,
            status=status,
            limit=limit
        )
        
        return {
            "success": True,
            "total": len(sessions),
            "sessions": sessions
        }
        
    except Exception as e:
        logger.error(f"获取会话列表失败: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/{session_id}")
async def get_session(session_id: str) -> Dict[str, Any]:
    """获取会话详情"""
    session_manager = get_session_manager()
    
    try:
        session_info = session_manager.get_session(session_id)
        if not session_info:
            raise HTTPException(status_code=404, detail=f"会话 {session_id} 不存在")
        
        return {
            "success": True,
            "session": session_info
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"获取会话详情失败: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/{session_id}")
async def terminate_session(
    session_id: str,
    reason: str = Query("admin_terminated", description="终止原因")
) -> Dict[str, Any]:
    """终止会话"""
    session_manager = get_session_manager()
    
    try:
        success, message = session_manager.terminate_session(session_id, reason)
        if not success:
            raise HTTPException(status_code=404, detail=message)
        
        return {
            "success": True,
            "message": message
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"终止会话失败: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/nodes/{node_name}")
async def get_node_sessions(node_name: str) -> Dict[str, Any]:
    """获取节点的会话统计"""
    session_manager = get_session_manager()
    
    try:
        stats = session_manager.get_node_sessions(node_name)
        return {
            "success": True,
            "stats": stats
        }
        
    except Exception as e:
        logger.error(f"获取节点会话统计失败: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/stats/rate-limit")
async def get_rate_limit_stats() -> Dict[str, Any]:
    """获取限流统计信息"""
    session_manager = get_session_manager()
    
    try:
        stats = session_manager.get_stats()
        return {
            "success": True,
            "stats": stats
        }
        
    except Exception as e:
        logger.error(f"获取限流统计失败: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.put("/config/rate-limit")
async def update_rate_limit_config(
    max_concurrent_per_node: Optional[int] = Body(None, description="每个节点最大并发数"),
    min_interval_seconds: Optional[int] = Body(None, description="最小间隔时间（秒）"),
    max_messages_per_interval: Optional[int] = Body(None, description="间隔内最大消息数"),
    session_timeout_hours: Optional[int] = Body(None, description="会话超时时间（小时）")
) -> Dict[str, Any]:
    """更新限流配置"""
    session_manager = get_session_manager()
    
    try:
        result = session_manager.update_rate_limit_config(
            max_concurrent_per_node=max_concurrent_per_node,
            min_interval_seconds=min_interval_seconds,
            max_messages_per_interval=max_messages_per_interval,
            session_timeout_hours=session_timeout_hours
        )
        
        return {
            "success": True,
            "message": "限流配置已更新",
            "config": result
        }
        
    except Exception as e:
        logger.error(f"更新限流配置失败: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/cleanup")
async def cleanup_old_sessions() -> Dict[str, Any]:
    """手动清理过期会话"""
    session_manager = get_session_manager()
    
    try:
        result = session_manager.cleanup_old_sessions()
        return {
            "success": True,
            "message": "已触发会话清理",
            "result": result
        }
        
    except Exception as e:
        logger.error(f"清理会话失败: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))