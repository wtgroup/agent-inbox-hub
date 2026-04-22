"""
节点路由 — /nodes/register, /nodes, /nodes/{name}
"""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional
from hub.services.nodes_registry import NodesRegistry

router = APIRouter(prefix="/nodes", tags=["nodes"])

# 全局单例（main.py 注入）
_registry: Optional[NodesRegistry] = None


def set_registry(r: NodesRegistry) -> None:
    global _registry
    _registry = r


def get_registry() -> NodesRegistry:
    if _registry is None:
        raise RuntimeError("Registry not initialized")
    return _registry


class RegisterRequest(BaseModel):
    name: str
    type: str
    chat_endpoint: Optional[str] = None
    endpoint: Optional[str] = None   # Web UI 传入的字段名
    notify_endpoint: Optional[str] = None
    secret: Optional[str] = None

    def _resolve_chat_endpoint(self) -> str:
        # endpoint 是 Web UI 的字段名，chat_endpoint 是规范名
        return self.chat_endpoint or self.endpoint or ""


class RegisterResponse(BaseModel):
    status: str
    node: str


@router.post("/register", response_model=RegisterResponse)
async def register_node(req: RegisterRequest) -> RegisterResponse:
    reg = get_registry()
    node = reg.register(
        name=req.name,
        node_type=req.type,
        chat_endpoint=req._resolve_chat_endpoint(),
        notify_endpoint=req.notify_endpoint,
        secret=req.secret,
    )
    return RegisterResponse(status="ok", node=node["name"])


@router.get("")
async def list_nodes() -> dict:
    reg = get_registry()
    reg.reload()  # 每次读取都从文件同步，保证一致性
    return {"nodes": reg.list_all()}


@router.get("/{name}")
async def get_node(name: str) -> dict:
    reg = get_registry()
    node = reg.get(name)
    if not node:
        raise HTTPException(404, f"Node not found: {name}")
    return node


@router.post("/{name}/heartbeat")
async def heartbeat(name: str) -> dict:
    reg = get_registry()
    ok = reg.heartbeat(name)
    if not ok:
        raise HTTPException(404, f"Node not found: {name}")
    return {"status": "ok"}


@router.delete("/{name}")
async def remove_node(name: str) -> dict:
    reg = get_registry()
    ok = reg.remove(name)
    if not ok:
        raise HTTPException(404, f"Node not found: {name}")
    return {"status": "ok"}


@router.post("/reload")
async def reload_nodes() -> dict:
    """从 nodes.json 重新加载节点，用于手动编辑配置文件后生效"""
    reg = get_registry()
    reg.reload()
    return {"status": "ok", "count": len(reg.list_all())}
