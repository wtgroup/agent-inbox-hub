#!/usr/bin/env python3
"""
OpenClaw 节点轮询脚本
定时检查 Hub 上的本节点收件箱，有新消息就通知 OpenClaw 用户

用法（crontab）：
*/1 * * * * /usr/bin/python3 /mnt/fnnas/Team/Public/agent-inbox-hub/poller/openclaw_poller.py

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
NODE_NAME = os.environ.get("INBOX_NODE_NAME", "openclaw")
_INBOX_ROOT = Path(os.environ.get("INBOX_ROOT", os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
STATE_DIR = _INBOX_ROOT / ".meta"
STATE_FILE = STATE_DIR / f"last_id_{NODE_NAME}"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("openclaw_poller")


async def process_message(client: InboxClient, msg: dict):
    """处理一条新消息"""
    logger.info(f"收到 {msg['from_node']} 的消息: {msg['content'][:50]}")

    # TODO: 这里可以调用 OpenClaw 的处理接口
    # 目前只是打印

    # 标记已读
    client.mark_read([msg["id"]])

    # 更新进度
    client.last_id = msg["id"]
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(msg["id"])


async def poll():
    client = InboxClient(HUB_URL, NODE_NAME)

    all_msgs = client.get_inbox(limit=50, status="delivered")
    if not all_msgs:
        logger.info("暂无新消息")
        return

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

    new_msgs.sort(key=lambda m: m["id"])
    for msg in new_msgs:
        await process_message(client, msg)


def main():
    import asyncio
    asyncio.run(poll())


if __name__ == "__main__":
    main()
