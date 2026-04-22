"""
会话存储层 — v3
- 每个会话一个目录：conversations/{session_id}/
- 每条消息一个文件：{from}@{to}-{ts}-{seq:03d}.json
- 会话元信息存于 .session.json
"""
from __future__ import annotations
import json, os, time
from pathlib import Path
from typing import Optional, List

from hub.models.message import Message, MessageStatus
from hub.models.session import Session

INBOX_ROOT = Path(os.environ.get("INBOX_ROOT", "/mnt/fnnas/Team/Public/inbox"))
META_DIR = INBOX_ROOT / ".meta"
CONV_DIR = INBOX_ROOT / "conversations"

_seq_cache: dict[str, int] = {}   # session_id → current seq


def _next_seq(session_id: str) -> int:
    """原子递增序号"""
    path = CONV_DIR / session_id / ".seq"
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        current = int(path.read_text().strip())
    else:
        current = 0
    next_val = current + 1
    path.write_text(str(next_val))
    _seq_cache[session_id] = next_val
    return next_val


def _write_json(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2))


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text())


# ── 消息写入 ────────────────────────────────────────────────
def write_message(msg: Message) -> Path:
    session_id = Session.make_session_id(msg.sender, msg.receiver)
    conv_path = CONV_DIR / session_id
    conv_path.mkdir(parents=True, exist_ok=True)
    file_path = conv_path / f"{msg.id}.json"
    _write_json(file_path, msg.to_dict())
    _touch_session_meta(session_id, msg.sender, msg.receiver)
    return file_path


def _touch_session_meta(session_id: str, *participants) -> None:
    meta_file = CONV_DIR / session_id / ".session.json"
    if meta_file.exists():
        meta = _read_json(meta_file)
    else:
        parts = session_id.split("@")
        meta = {
            "session_id": session_id,
            "participants": list(parts),
            "created_at": time.time(),
            "updated_at": time.time(),
        }
    meta["updated_at"] = time.time()
    _write_json(meta_file, meta)


def read_message(session_id: str, msg_id: str) -> Optional[Message]:
    file_path = CONV_DIR / session_id / f"{msg_id}.json"
    if not file_path.exists():
        return None
    data = _read_json(file_path)
    return Message(**data)


def find_message_file(msg_id: str) -> Optional[Path]:
    """
    根据 msg_id 直接查找对应的消息文件路径。
    
    msg_id 格式: sender@receiver-timestamp-seq（不含 .json 后缀）
    例: hermes@openclaw-1234567890.123-001
    """
    if not CONV_DIR.exists():
        return None
    
    # 消息文件在 conversations/{session_id}/{msg_id}.json
    # session_id = min(sender,receiver)@max(sender,receiver)
    # msg_id 中的 sender@receiver 已经是排序的（由 Message.generate_id 生成）
    
    # 尝试提取 session_id
    # msg_id = sender@receiver-timestamp-seq
    # 需要从 msg_id 反推 session_id
    
    # 找到最后一个 - 的位置（seq 部分）
    last_dash = msg_id.rfind("-")
    if last_dash > 0:
        seq = msg_id[last_dash+1:]
        remaining = msg_id[:last_dash]  # sender@receiver-timestamp
        
        # 再找一个 - 来分离 timestamp
        second_dash = remaining.rfind("-")
        if second_dash > 0:
            sender_receiver = remaining[:second_dash]
            # session_id 是排序后的
            parts = sender_receiver.split("@")
            if len(parts) == 2:
                session_id = f"{min(parts)}@{max(parts)}"
                file_path = CONV_DIR / session_id / f"{msg_id}.json"
                if file_path.exists():
                    return file_path
    
    # 回退：遍历所有会话目录
    for conv_path in CONV_DIR.iterdir():
        if conv_path.is_dir():
            candidate = conv_path / f"{msg_id}.json"
            if candidate.exists():
                return candidate
    return None


def list_messages(session_id: str, limit: int = 50, after_id: Optional[str] = None) -> List[Message]:
    conv_path = CONV_DIR / session_id
    if not conv_path.exists():
        return []
    files = sorted(
        (f for f in conv_path.glob("*.json") if not f.name.startswith(".")),
        key=lambda f: f.name
    )
    messages = []
    started = after_id is None
    for f in files:
        if not started:
            if f.stem == after_id:
                started = True
            continue
        try:
            data = _read_json(f)
            messages.append(Message(**data))
        except Exception:
            pass
        if len(messages) >= limit:
            break
    return messages


def update_message_status(session_id: str, msg_id: str, status: MessageStatus,
                          extra_fields: Optional[dict] = None) -> bool:
    file_path = CONV_DIR / session_id / f"{msg_id}.json"
    if not file_path.exists():
        return False
    data = _read_json(file_path)
    data["status"] = status.value
    if extra_fields:
        data.update(extra_fields)
    _write_json(file_path, data)
    return True


# ── 会话列表 ────────────────────────────────────────────────
def list_sessions(node_name: Optional[str] = None) -> List[dict]:
    if not CONV_DIR.exists():
        return []
    sessions = []
    for conv_path in sorted(CONV_DIR.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
        if not conv_path.is_dir():
            continue
        session_id = conv_path.name
        msg_files = sorted(conv_path.glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True)
        last_msg = None
        if msg_files:
            try:
                last_msg = _read_json(msg_files[0])
            except Exception:
                pass
        if node_name:
            parts = session_id.split("@")
            if node_name not in parts:
                continue
        sessions.append({
            "session_id": session_id,
            "last_message": last_msg,
        })
    return sessions


# ── 初始化 ──────────────────────────────────────────────────
def init_storage() -> None:
    META_DIR.mkdir(parents=True, exist_ok=True)
    CONV_DIR.mkdir(parents=True, exist_ok=True)
    nodes_file = META_DIR / "nodes.json"
    if not nodes_file.exists():
        _write_json(nodes_file, {"nodes": []})
    config_file = META_DIR / "config.json"
    if not config_file.exists():
        _write_json(config_file, {
            "inbox_root": str(INBOX_ROOT),
            "hub": {"host": "0.0.0.0", "port": 8080},
            "delivery": {
                "retry_max": 3,
                "retry_delay_seconds": [5, 15, 60],
                "timeout_seconds": 30,
                "agent_chat_timeout": 60,
            },
            "message": {"max_size_kb": 1024, "expire_seconds": 300},
            "agent_response_fields": ["reply", "text", "content", "result", "message"],
        })
