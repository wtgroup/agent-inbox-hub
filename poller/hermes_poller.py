#!/usr/bin/env python3
"""
Hermes 节点轮询脚本
定时检查 Hub 上的本节点收件箱，有新消息就通过飞书通知用户

用法（crontab）：
*/1 * * * * /usr/bin/python3 /mnt/fnnas/Team/Public/agent-inbox-hub/poller/hermes_poller.py

依赖：pip install httpx pyyaml requests
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import json
import time
import logging
from pathlib import Path
from poller.common.inbox_client import InboxClient

# ======== 配置 ========
HUB_URL = os.environ.get("INBOX_HUB_URL", "http://localhost:8080")
NODE_NAME = os.environ.get("INBOX_NODE_NAME", "hermes")
_INBOX_ROOT = Path(os.environ.get("INBOX_ROOT", os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
STATE_DIR = _INBOX_ROOT / ".meta"
STATE_FILE = STATE_DIR / f"last_id_{NODE_NAME}"

# 飞书配置（可选，不配置则只打印）
FEISHU_APP_ID = os.environ.get("FEISHU_APP_ID", "")
FEISHU_APP_SECRET = os.environ.get("FEISHU_APP_SECRET", "")
FEISHU_RECEIVE_ID = os.environ.get("FEISHU_RECEIVE_ID", "")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("hermes_poller")


def feishu_sign(secret: str, timestamp: str, body: str) -> str:
    import base64, hmac, hashlib
    key = secret.encode("utf-8")
    message = f"{timestamp}\n{body}".encode("utf-8")
    mac = hmac.new(key, message, digestmod=hashlib.sha256)
    return base64.b64encode(mac.digest()).decode("utf-8")


async def notify_feishu(text: str) -> bool:
    """通过飞书机器人通知用户"""
    if not all([FEISHU_APP_ID, FEISHU_APP_SECRET, FEISHU_RECEIVE_ID]):
        logger.info(f"[飞书未配置] {text}")
        return False

    import httpx
    async with httpx.AsyncClient(timeout=10) as client:
        # 获取 token
        resp = await client.post(
            "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal",
            json={"app_id": FEISHU_APP_ID, "app_secret": FEISHU_APP_SECRET},
        )
        token = resp.json().get("tenant_access_token")
        if not token:
            logger.error("获取飞书 token 失败")
            return False

        # 发消息
        msg_body = {
            "receive_id": FEISHU_RECEIVE_ID,
            "msg_type": "text",
            "content": json.dumps({"text": f"[Hermes]\n{text}"}),
        }
        ts = str(int(time.time()))
        sign = feishu_sign(FEISHU_APP_SECRET, ts, json.dumps(msg_body))

        resp = await client.post(
            "https://open.feishu.cn/open-apis/im/v1/messages",
            headers={"Authorization": f"Bearer {token}"},
            params={"timestamp": ts, "sign": sign},
            json=msg_body,
        )
        result = resp.json()
        if result.get("code") != 0:
            logger.error(f"飞书消息发送失败: {result}")
            return False
        return True


async def process_message(client: InboxClient, msg: dict):
    """处理一条新消息"""
    logger.info(f"收到 {msg['from_node']} 的消息: {msg['content'][:50]}")

    # TODO: 这里可以调用 Hermes 的 /chat 接口做实际处理
    # 目前只是通知用户
    preview = f"📩 来自 [{msg['from_node']}] 的消息:\n{msg['content']}"
    await notify_feishu(preview)

    # 标记已读
    client.mark_read([msg["id"]])

    # 更新进度
    client.last_id = msg["id"]
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(msg["id"])


async def poll():
    client = InboxClient(HUB_URL, NODE_NAME)

    # 获取新消息（status=delivered）
    all_msgs = client.get_inbox(limit=50, status="delivered")
    if not all_msgs:
        logger.info("暂无新消息")
        return

    # 过滤出 > last_id 的
    new_msgs = []
    if client.last_id:
        for m in all_msgs:
            if m["id"] > client.last_id:
                new_msgs.append(m)
    else:
        new_msgs = all_msgs

    if not new_msgs:
        logger.info("暂无新消息")
        return

    # 按时间顺序处理
    new_msgs.sort(key=lambda m: m["id"])
    for msg in new_msgs:
        await process_message(client, msg)


def main():
    import asyncio
    asyncio.run(poll())


if __name__ == "__main__":
    main()
