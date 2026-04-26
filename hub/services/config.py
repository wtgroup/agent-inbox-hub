"""
配置管理 — 所有配置从本模块统一出入口
"""
from __future__ import annotations
import json
from pathlib import Path

# INBOX_ROOT = 项目根目录（hub/ 的父目录，即 agent-inbox-hub/）
# __file__ = hub/services/config.py → dirname×3 = agent-inbox-hub/
INBOX_ROOT = Path(__file__).resolve().parent.parent.parent
META_DIR = INBOX_ROOT / ".meta"
CONFIG_FILE = META_DIR / "config.json"


class ConfigStore:
    def __init__(self):
        self._config: dict = {}
        self.load()

    def load(self) -> None:
        if CONFIG_FILE.exists():
            self._config = json.loads(CONFIG_FILE.read_text())
        else:
            self._config = {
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
