"""文件存储"""
import json
import aiofiles
import os
from pathlib import Path
from typing import List, Optional
from datetime import datetime

INBOX_ROOT = Path("/mnt/fnnas/Team/Public/inbox")


def get_node_dir(node_name: str, sub: str = "inbox") -> Path:
    return INBOX_ROOT / node_name / sub


def get_meta_path() -> Path:
    return INBOX_ROOT / ".meta"


def ensure_node_dirs(node_name: str):
    for sub in ["inbox", "sent", "done"]:
        get_node_dir(node_name, sub).mkdir(parents=True, exist_ok=True)
    get_meta_path().mkdir(parents=True, exist_ok=True)


async def write_message(node_name: str, sub: str, msg_id: str, data: dict) -> Path:
    ensure_node_dirs(node_name)
    path = get_node_dir(node_name, sub) / f"{msg_id}.json"
    async with aiofiles.open(path, "w", encoding="utf-8") as f:
        await f.write(json.dumps(data, ensure_ascii=False, indent=2))
    return path


async def read_message(node_name: str, sub: str, msg_id: str) -> Optional[dict]:
    path = get_node_dir(node_name, sub) / f"{msg_id}.json"
    if not path.exists():
        return None
    async with aiofiles.open(path, "r", encoding="utf-8") as f:
        content = await f.read()
    return json.loads(content)


async def list_messages(node_name: str, sub: str, limit: int = 50) -> List[dict]:
    msg_dir = get_node_dir(node_name, sub)
    if not msg_dir.exists():
        return []
    files = sorted(msg_dir.glob("*.json"), key=lambda p: p.name, reverse=True)[:limit]
    results = []
    for f in files:
        async with aiofiles.open(f, "r", encoding="utf-8") as fp:
            results.append(json.loads(await fp.read()))
    return results


async def update_message_status(node_name: str, sub: str, msg_id: str, status: str, extra: dict = None):
    data = await read_message(node_name, sub, msg_id)
    if data:
        data["status"] = status
        if extra:
            data.update(extra)
        await write_message(node_name, sub, msg_id, data)


async def move_message(node_name: str, from_sub: str, to_sub: str, msg_id: str):
    data = await read_message(node_name, from_sub, msg_id)
    if data:
        await write_message(node_name, to_sub, msg_id, data)
        path = get_node_dir(node_name, from_sub) / f"{msg_id}.json"
        if path.exists():
            path.unlink()


async def load_json(path: Path) -> dict:
    if not path.exists():
        return {}
    async with aiofiles.open(path, "r", encoding="utf-8") as f:
        return json.loads(await f.read())


async def save_json(path: Path, data: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    async with aiofiles.open(path, "w", encoding="utf-8") as f:
        await f.write(json.dumps(data, ensure_ascii=False, indent=2))
