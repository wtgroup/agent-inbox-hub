"""
通用回调服务器 — 各节点共用
暴露 POST /callback 接收 Hub 的消息推送
"""
from fastapi import FastAPI, Request
from pydantic import BaseModel
import logging

logger = logging.getLogger("callback_server")


class CallbackPayload(BaseModel):
    from_node: str
    to_node: str
    reply_to: str = None
    content: str
    type: str = "response"


def create_callback_app(on_message_callback=None):
    """创建回调 FastAPI app
    on_message_callback: 收到消息时的处理函数，签名 (from_node, content, reply_to) -> None
    """
    app = FastAPI()

    @app.post("/callback")
    async def receive(payload: CallbackPayload):
        logger.info(f"收到 {payload.from_node} 的消息: {payload.content[:50]}")
        if on_message_callback:
            try:
                on_message_callback(payload.from_node, payload.content, payload.reply_to)
            except Exception as e:
                logger.error(f"处理消息失败: {e}")
        return {"status": "ok"}

    return app
