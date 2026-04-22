#!/usr/bin/env python3
"""测试用回调服务器 — 模拟 Hermes 或 OpenClaw 接收消息"""
import sys
sys.path.insert(0, '/mnt/fnnas/Team/Public/inbox')

from fastapi import FastAPI
from pydantic import BaseModel
import uvicorn
import asyncio

app = FastAPI()
NODE_NAME = sys.argv[1] if len(sys.argv) > 1 else "test"
REPLY_MODE = "--reply" in sys.argv


class CallbackPayload(BaseModel):
    from_node: str
    to_node: str
    reply_to: str = None
    content: str
    type: str = "response"


@app.post("/callback")
async def receive(payload: CallbackPayload):
    print(f"[{NODE_NAME}] 收到 {payload.from_node} 的消息: {payload.content}")
    if REPLY_MODE and payload.reply_to:
        # 自动回复
        await asyncio.sleep(1)
        try:
            import httpx
            resp = await httpx.AsyncClient(timeout=10).post(
                "http://localhost:8080/callback",
                json={
                    "from_node": NODE_NAME,
                    "to_node": payload.from_node,
                    "reply_to": payload.reply_to,
                    "content": f"[{NODE_NAME} 自动回复]: 收到你的消息了",
                    "type": "response",
                }
            )
            print(f"[{NODE_NAME}] 回复已发送: {resp.json()}")
        except Exception as e:
            print(f"[{NODE_NAME}] 回复失败: {e}")
    return {"status": "ok"}


if __name__ == "__main__":
    port = 9001 if NODE_NAME == "hermes" else 9002
    print(f"[{NODE_NAME}] 启动回调服务器 on port {port}")
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="info")
