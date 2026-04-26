"""
Inbox Hub — 消息总线 v3
Hub 直调 Agent 模式，/inbox/send 返回即投递
"""
import os
import sys
import logging
from pathlib import Path
from logging.handlers import RotatingFileHandler

# inbox/ 目录
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware

from hub.storage.session_storage import init_storage
from hub.services.nodes_registry import NodesRegistry
from hub.services.config import ConfigStore
from hub.services.delivery import DeliveryService
from hub.services.delivery import set_nodes_registry_getter
from hub.routers import inbox, conversations, nodes, notify, hub_integration, config, downloads, sessions
from hub.utils.trace import TraceIdFormatter, TraceIdMiddleware


# ── 日志配置 ───────────────────────────────────────────────────
def setup_logging(log_file: str = "/tmp/inboxhub/app.log") -> None:
    """配置结构化日志：时间 | 级别 | logger名:方法:行号 | 消息"""
    # 创建 formatter：结构化格式，traceId 通过 LoggerAdapter 注入 extra
    formatter = TraceIdFormatter(
        fmt="%(asctime)s | %(levelname)-5s | %(name)s:%(funcName)s:%(lineno)d | [%(trace_id)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )

    # 文件 handler（轮转，最大 10MB，保留 3 个文件）
    file_handler = RotatingFileHandler(
        log_file, maxBytes=10 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)
    file_handler.setLevel(logging.DEBUG)

    # 控制台 handler（uvicorn 默认输出仍保留）
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    console_handler.setLevel(logging.INFO)

    # 根 logger
    root_logger = logging.getLogger()
    root_logger.setLevel(logging.DEBUG)
    # 避免重复添加 handler
    if not root_logger.handlers:
        root_logger.addHandler(file_handler)
        root_logger.addHandler(console_handler)

    # uvicorn 日志降级，减少噪音
    for ulogger in ["uvicorn", "uvicorn.error", "uvicorn.access"]:
        logging.getLogger(ulogger).setLevel(logging.WARNING)
        logging.getLogger(ulogger).propagate = True

# ── App ─────────────────────────────────────────────────────
app = FastAPI(title="Inbox Hub v3", version="3.0")

# 添加 traceId 中间件（在所有其他中间件之前）
app.add_middleware(TraceIdMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── 初始化 ───────────────────────────────────────────────────
INBOX_ROOT = Path(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LOG_FILE = os.environ.get("HUB_LOG_FILE", "/tmp/inboxhub/app.log")

# 确保日志目录存在
os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)

setup_logging(LOG_FILE)
logger = logging.getLogger("hub.main")
logger.info("Inbox Hub v3 启动中...")

init_storage()

nodes_registry = NodesRegistry()
config_store = ConfigStore()

# DeliveryService 懒引用节点注册表（避免重启后节点丢失）
delivery_service = DeliveryService(config=config_store.get())
set_nodes_registry_getter(lambda: nodes_registry)

# 注入单例
nodes.set_registry(nodes_registry)
inbox.set_delivery(delivery_service)
inbox.set_inbox_logger(logging.getLogger("hub.inbox"))
from hub.services.delivery import set_delivery_logger
set_delivery_logger(logging.getLogger("hub.services.delivery"))

# ── 挂载路由 ────────────────────────────────────────────────
app.include_router(inbox.router)
app.include_router(conversations.router)
app.include_router(nodes.router)
app.include_router(notify.router)
app.include_router(hub_integration.router)
app.include_router(config.router)
app.include_router(downloads.router)
app.include_router(sessions.router)

# 注入 Hub URL 到 config router（让 Agent 知道回调地址）
_cfg = config_store.get("hub")
_hub_host = _cfg.get("host", "0.0.0.0")
_hub_port = _cfg.get("port", 8080)
# 优先用可被局域网访问的地址；如果配置了 public_url 则用那个
_public_url = _cfg.get("public_url")
if _public_url:
    config.set_hub_url(_public_url.rstrip("/"))
else:
    # 探测本机 IP（生产环境建议在配置中指定 public_url）
    import socket
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        local_ip = s.getsockname()[0]
        s.close()
    except Exception:
        local_ip = "localhost"
    config.set_hub_url(f"http://{local_ip}:{_hub_port}")


# ── 健康检查 ─────────────────────────────────────────────────
@app.get("/health")
async def health() -> dict:
    return {
        "status": "ok",
        "hub": "online",
        "nodes_online": nodes_registry.online_count,
        "nodes_total": len(nodes_registry.list_all()),
        "inbox_root": INBOX_ROOT,
    }


# ── Web UI ───────────────────────────────────────────────────
web_dir = os.path.join(os.path.dirname(__file__), "..", "web")
if os.path.exists(web_dir):
    app.mount("/web", StaticFiles(directory=web_dir, html=True), name="web")


# ── 启动 ─────────────────────────────────────────────────────
if __name__ == "__main__":
    import uvicorn

    cfg = config_store.get("hub")
    host = cfg.get("host", "0.0.0.0")
    port = cfg.get("port", 8080)
    logger.info(f"Hub 启动: http://{host}:{port}")

    uvicorn.run(
        app,                     # FastAPI/Starlette 等 ASGI 应用实例
        host      = host,
        port      = port,
        reload    = False,       # 生产环境关闭热重载
        log_level = "warning",   # uvicorn 内部日志由我们的 handler 接管
    )
