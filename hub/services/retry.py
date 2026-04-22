"""重试队列服务 — 扫描 pending 消息并重试投递"""
import asyncio
import logging
from hub.storage.file_storage import (
    INBOX_ROOT, get_node_dir, read_message, update_message_status,
    load_json
)
from hub.models.message import MessageStatus
from hub.services.delivery import _deliver

logger = logging.getLogger("hub.retry")


async def start_retry_worker():
    """定期扫描 pending 消息进行重试"""
    while True:
        await asyncio.sleep(30)
        try:
            await scan_and_retry()
        except Exception as e:
            logger.error(f"重试扫描异常: {e}")


async def scan_and_retry():
    """扫描所有 pending 消息"""
    meta = await load_json(INBOX_ROOT / ".meta" / "nodes.json")
    nodes = [n["name"] for n in meta.get("nodes", [])]

    for node_name in nodes:
        sent_dir = get_node_dir(node_name, "sent")
        if not sent_dir.exists():
            continue
        for f in sent_dir.glob("*.json"):
            msg_id = f.stem
            msg = await read_message(node_name, "sent", msg_id)
            if msg and msg.get("status") == "pending" and msg.get("retry_count", 0) > 0:
                logger.info(f"重试投递 {msg_id} -> {msg['to_node']}")
                await _deliver(msg_id, msg["to_node"])
