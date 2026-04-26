"""
Hub Integration 路由 — Hub 作为"消息平台"被 Hermes HubAdapter 调用

注意：根据陛下的指示，废弃 /receive 接口，避免机器人之间无休止互相聊天。
所有消息只通过 /inbox/send 一个入口，由 Hub 单向投递到目标节点。
"""
from fastapi import APIRouter
import logging

router = APIRouter(prefix="", tags=["hub_integration"])

logger = logging.getLogger(__name__)


@router.get("/health")
async def hub_integration_health():
    """Hub 健康检查，供 HubAdapter 验证连接"""
    return {"status": "ok", "role": "hub"}
