"""
traceId 生成工具 — 基于 murmurhash3 的简短唯一 ID
"""
import struct
import zlib
import time
from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware


# ── murmurhash3 ────────────────────────────────────────────────────────────────


def _murmurhash3(data: bytes, seed: int = 0) -> int:
    """
    Pure-Python murmurhash3_32 实现。
    高效、均匀分布、无外部依赖。
    """
    c1 = 0xCC9E2D51
    c2 = 0x1B873593
    nblocks = len(data) // 4

    h1 = seed
    for i in range(nblocks):
        k1 = struct.unpack("<I", data[i * 4 : i * 4 + 4])[0]
        k1 = (k1 * c1) & 0xFFFFFFFF
        k1 = ((k1 << 15) | (k1 >> 17)) & 0xFFFFFFFF
        k1 = (k1 * c2) & 0xFFFFFFFF
        h1 ^= k1
        h1 = ((h1 << 13) | (h1 >> 19)) & 0xFFFFFFFF
        h1 = ((h1 * 5) + 0xE6546B64) & 0xFFFFFFFF

    tail = data[nblocks * 4 :]
    k1 = 0
    for i, byte in enumerate(tail):
        k1 ^= byte << (i * 8)
    k1 = (k1 * c1) & 0xFFFFFFFF
    k1 = ((k1 << 15) | (k1 >> 17)) & 0xFFFFFFFF
    k1 = (k1 * c2) & 0xFFFFFFFF
    h1 ^= k1

    h1 ^= len(data)
    h1 ^= h1 >> 16
    h1 = (h1 * 0x85EBCA6B) & 0xFFFFFFFF
    h1 ^= h1 >> 13
    h1 = (h1 * 0xC2B2AE35) & 0xFFFFFFFF
    h1 ^= h1 >> 16
    return h1


def generate_trace_id(payload: bytes | str) -> str:
    """
    生成8位十六进制 traceId。

    Args:
        payload: 请求体内容，用于生成唯一哈希

    Returns:
        8位 hex 字符串，如 "a3f7c2d1"
    """
    if isinstance(payload, str):
        payload = payload.encode("utf-8")
    h = _murmurhash3(payload, seed=2024)
    return f"{h & 0xFFFFFFFF:08x}"


# ── traceId context（asyncio-safe）────────────────────────────────────────────
import contextvars

_current_trace_id: contextvars.ContextVar[str] = contextvars.ContextVar(
    "trace_id", default="-"
)


def set_trace_id(tid: str) -> None:
    _current_trace_id.set(tid)


def get_trace_id() -> str:
    return _current_trace_id.get()


# ── Task wrapper for traceId propagation ──────────────────────────────────────
import asyncio
import functools
from typing import Callable, Any, Coroutine, Optional


def trace_task(
    func: Optional[Callable[..., Coroutine[Any, Any, Any]]] = None,
    *,
    trace_id: Optional[str] = None
) -> Callable[..., Coroutine[Any, Any, Any]] | Callable[..., Callable[..., Coroutine[Any, Any, Any]]]:
    """
    装饰器/工厂：为异步函数自动传递 traceId。
    
    用法：
        # 方式1：作为装饰器（自动捕获当前 traceId）
        @trace_task
        async def my_background_task():
            logger.info("Processing...")
        
        # 方式2：作为装饰器并指定 traceId
        @trace_task(trace_id="custom123")
        async def my_background_task():
            logger.info("Processing...")
        
        # 方式3：手动包装（自动捕获当前 traceId）
        wrapped = trace_task(my_async_func)
        asyncio.create_task(wrapped())
        
        # 方式4：手动包装并指定 traceId
        wrapped = trace_task(my_async_func, trace_id="custom123")
        asyncio.create_task(wrapped())
    
    Args:
        func: 要包装的异步函数（可选，用于装饰器语法）
        trace_id: 要使用的 traceId，如果为 None 则使用调用时的当前上下文
    
    Returns:
        包装后的异步函数
    """
    
    def decorator(
        coro_func: Callable[..., Coroutine[Any, Any, Any]],
        fixed_trace_id: Optional[str] = None
    ) -> Callable[..., Coroutine[Any, Any, Any]]:
        """内部装饰器实现"""
        
        # ✅ 在装饰器应用阶段捕获 traceId（外层），而不是在 wrapper 调用时
        if fixed_trace_id is not None:
            captured_trace_id = fixed_trace_id
        else:
            captured_trace_id = get_trace_id()
        
        @functools.wraps(coro_func)
        async def wrapper(*args, **kwargs):
            # 设置捕获到的 traceId 到当前 context
            set_trace_id(captured_trace_id)
            
            try:
                return await coro_func(*args, **kwargs)
            finally:
                # 清理（可选）
                pass
        
        return wrapper
    
    # 判断是哪种调用方式：
    # 1. @trace_task （无参数）- func 是异步函数
    # 2. @trace_task(trace_id="xxx") （有参数）- func 是 None
    # 3. trace_task(func) （手动包装）- func 是异步函数
    # 4. trace_task(func, trace_id="xxx") （手动包装带参数）- func 是异步函数
    
    if func is not None:
        # 情况 1 或 3：直接装饰/包装，没有指定 trace_id 参数
        return decorator(func, fixed_trace_id=None)
    else:
        # 情况 2 或 4：返回装饰器，等待被应用
        return lambda f: decorator(f, fixed_trace_id=trace_id)


def schedule_trace_task(
    coro_func: Callable[..., Coroutine[Any, Any, Any]],
    trace_id: str = None,
    *args,
    **kwargs
) -> asyncio.Task:
    """
    创建并调度一个带有 traceId 上下文的异步任务。
    
    这是 trace_task 的便捷版本，直接返回 asyncio.Task 对象。
    
    Args:
        coro_func: 异步函数
        trace_id: 要使用的 traceId，如果为 None 则使用当前上下文的 traceId
        *args: 传递给异步函数的位置参数
        **kwargs: 传递给异步函数的关键字参数
    
    Returns:
        asyncio.Task 对象
    
    用法：
        # 自动捕获当前 traceId
        task = schedule_trace_task(my_async_func, arg1, arg2)
        
        # 指定特定的 traceId
        task = schedule_trace_task(my_async_func, trace_id="custom123", arg1)
    """
    wrapped = trace_task(coro_func, trace_id=trace_id)
    return asyncio.create_task(wrapped(*args, **kwargs))


# ── traceId 日志格式化器 ───────────────────────────────────────────────────────
import logging


class TraceIdLoggerAdapter(logging.LoggerAdapter):
    """
    自动注入 traceId 的 LoggerAdapter。
    process() 只设置 extra，由 TraceIdFormatter 统一渲染 [tid]。
    """

    def process(self, msg, kwargs):
        tid = get_trace_id()
        if "extra" not in kwargs:
            kwargs["extra"] = {}
        kwargs["extra"]["trace_id"] = tid
        return msg, kwargs


class TraceIdFormatter(logging.Formatter):
    """
    结构化日志格式化器，自动处理 traceId。
    - 有 traceId：显示 [tid]
    - 无 traceId（如 root logger 的记录）：显示 [-]
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._default_tid = "-"

    def format(self, record: logging.LogRecord) -> str:
        # 确保 trace_id 字段存在，避免 KeyError
        if not hasattr(record, "trace_id") or record.trace_id is None:
            record.trace_id = self._default_tid
        return super().format(record)



class TraceIdMiddleware(BaseHTTPMiddleware):
    """
    FastAPI 中间件：为每个请求自动生成 traceId，并记录请求日志。
    
    功能：
    1. 从请求头 X-Trace-Id 提取或生成新的 traceId
    2. 将 traceId 注入到响应头
    3. 设置 contextvars 供整个请求链路使用
    4. 记录请求开始和结束的日志（包含耗时）
    """

    async def dispatch(self, request: Request, call_next):
        # 1. 获取或生成 traceId
        trace_id = request.headers.get("X-Trace-Id")
        if not trace_id:
            import uuid
            import secrets
            trace_id = generate_trace_id(f"{uuid.uuid4()}{secrets.token_hex(8)}".encode())
        
        # 2. 设置到 contextvars
        set_trace_id(trace_id)
        
        # 3. 记录请求开始
        start_time = time.time()
        logger = logging.getLogger("hub.middleware")
        adapter = TraceIdLoggerAdapter(logger, {})
        
        method = request.method
        path = request.url.path
        client_host = request.client.host if request.client else "unknown"
        
        adapter.info(f"→ {method} {path} from {client_host}")
        
        # 4. 处理请求
        try:
            response = await call_next(request)
            
            # 5. 注入 traceId 到响应头
            response.headers["X-Trace-Id"] = trace_id
            
            # 6. 记录请求结束
            process_time = time.time() - start_time
            status_code = response.status_code
            adapter.info(
                f"← {method} {path} completed in {process_time:.3f}s "
                f"[status={status_code}]"
            )
            
            return response
            
        except Exception as e:
            # 7. 记录异常
            process_time = time.time() - start_time
            adapter.error(
                f"✗ {method} {path} failed after {process_time:.3f}s: "
                f"{type(e).__name__}: {str(e)}",
                exc_info=True
            )
            raise