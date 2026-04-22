"""节点状态监控服务"""
import asyncio
import time
import logging
from hub.storage.file_storage import load_json, save_json, INBOX_ROOT

logger = logging.getLogger("hub.node_monitor")


async def start_monitor():
    """定期检查节点心跳，更新 offline 状态"""
    while True:
        await asyncio.sleep(30)
        try:
            data = await load_json(INBOX_ROOT / ".meta" / "nodes.json")
            now = time.time()
            updated = False
            for node in data.get("nodes", []):
                if node.get("status") == "online" and node.get("last_seen"):
                    if now - node["last_seen"] > 60:
                        node["status"] = "offline"
                        updated = True
                        logger.info(f"节点 {node['name']} 已离线")
            if updated:
                await save_json(INBOX_ROOT / ".meta" / "nodes.json", data)
        except Exception as e:
            logger.error(f"节点监控异常: {e}")
