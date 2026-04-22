"""
节点注册表 — 内存 + 文件双写
"""
from __future__ import annotations
import json, time, threading
from pathlib import Path
from typing import Optional

META_DIR = Path("/mnt/fnnas/Team/Public/inbox/.meta")
NODES_FILE = META_DIR / "nodes.json"
CONFIG_FILE = META_DIR / "config.json"
_lock = threading.RLock()


class NodesRegistry:
    def __init__(self):
        self._nodes: dict[str, dict] = {}
        self.load()

    def load(self) -> None:
        if NODES_FILE.exists():
            data = json.loads(NODES_FILE.read_text())
            with _lock:
                self._nodes = {}
                for node in data.get("nodes", []):
                    self._nodes[node["name"]] = node

    def reload(self) -> None:
        """重新从文件加载，用于手动编辑 nodes.json 后生效"""
        self.load()

    def save(self) -> None:
        META_DIR.mkdir(parents=True, exist_ok=True)
        data = {"nodes": list(self._nodes.values())}
        NODES_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2))

    def register(self, name: str, node_type: str, chat_endpoint: str,
                 notify_endpoint: Optional[str] = None,
                 secret: Optional[str] = None) -> dict:
        with _lock:
            now = time.time()
            node = {
                "name": name,
                "type": node_type,
                "chat_endpoint": chat_endpoint,
                "notify_endpoint": notify_endpoint,
                "secret": secret,
                "status": "online",
                "last_seen": now,
                "registered_at": now,
            }
            if name in self._nodes:
                node["registered_at"] = self._nodes[name].get("registered_at", now)
            self._nodes[name] = node
            self.save()
            return node

    def get(self, name: str) -> Optional[dict]:
        return self._nodes.get(name)

    def list_all(self) -> list[dict]:
        return list(self._nodes.values())

    def heartbeat(self, name: str) -> bool:
        if name in self._nodes:
            self._nodes[name]["last_seen"] = time.time()
            self._nodes[name]["status"] = "online"
            self.save()
            return True
        return False

    def remove(self, name: str) -> bool:
        with _lock:
            if name in self._nodes:
                del self._nodes[name]
                self.save()
                return True
            return False

    @property
    def online_count(self) -> int:
        return sum(1 for n in self._nodes.values() if n.get("status") == "online")


class ConfigStore:
    def __init__(self):
        self._config: dict = {}
        self.load()

    def load(self) -> None:
        if CONFIG_FILE.exists():
            self._config = json.loads(CONFIG_FILE.read_text())
        else:
            self._config = {
                "inbox_root": "/mnt/fnnas/Team/Public/inbox",
                "hub": {"host": "0.0.0.0", "port": 8080},
                "delivery": {
                    "retry_max": 3,
                    "retry_delay_seconds": [5, 15, 60],
                    "timeout_seconds": 30,
                    "agent_chat_timeout": 60,
                },
                "message": {"max_size_kb": 1024, "expire_seconds": 300},
                "agent_response_fields": ["reply", "text", "content", "result", "message"],
            }

    def save(self) -> None:
        META_DIR.mkdir(parents=True, exist_ok=True)
        CONFIG_FILE.write_text(json.dumps(self._config, ensure_ascii=False, indent=2))

    def get(self, key: str = None):
        if key is None:
            return self._config
        return self._config.get(key)

    def update(self, updates: dict) -> None:
        self._config.update(updates)
        self.save()
