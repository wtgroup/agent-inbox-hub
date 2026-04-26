# trace_task 使用指南

## 概述

本模块提供了自动在异步任务中传递 traceId 的工具，确保在整个请求链路（包括后台异步任务）中保持 traceId 的一致性，便于日志追踪和问题排查。

## 核心功能

### `trace_task` - 统一的装饰器/包装器

`trace_task` 是一个多功能工具，既可以作为装饰器使用，也可以手动调用进行包装。

#### 用法 1：作为装饰器（自动捕获当前 traceId）

```python
from hub.utils.trace import trace_task

@trace_task
async def my_background_task(user_id: str):
    # 这里会自动使用父线程的 traceId
    logger.info(f"Processing user {user_id}")
    await asyncio.sleep(1)
    return f"Done: {user_id}"

# 使用时直接调用
result = await my_background_task("user123")
```

**特点：**
- ✅ 简洁优雅，代码侵入性最小
- ✅ 自动捕获当前上下文的 traceId
- ⚠️ 只能使用当前上下文的 traceId，不能自定义

---

#### 用法 2：作为装饰器并指定 traceId

```python
from hub.utils.trace import trace_task

@trace_task(trace_id="custom_trace_123")
async def my_background_task(user_id: str):
    # 这里会使用指定的 traceId
    logger.info(f"Processing user {user_id}")
    await asyncio.sleep(1)
    return f"Done: {user_id}"
```

**特点：**
- ✅ 可以指定固定的 traceId
- ✅ 适合需要独立追踪的任务
- ⚠️ traceId 在装饰时就固定了

---

#### 用法 3：手动包装（自动捕获当前 traceId）

```python
from hub.utils.trace import trace_task

async def process_data(data: dict, timeout: int = 30):
    logger.info(f"Processing data with timeout {timeout}s")
    await asyncio.sleep(timeout)
    return {"status": "completed"}

# 手动包装，自动捕获当前的 traceId
wrapped = trace_task(process_data)
result = await wrapped(data={"key": "value"}, timeout=10)
```

**特点：**
- ✅ 灵活，可以在运行时决定何时包装
- ✅ 自动捕获当前上下文的 traceId
- ✅ 可以多次复用包装后的函数

---

#### 用法 4：手动包装并指定 traceId

```python
from hub.utils.trace import trace_task

async def process_data(data: dict, timeout: int = 30):
    logger.info(f"Processing data with timeout {timeout}s")
    await asyncio.sleep(timeout)
    return {"status": "completed"}

# 手动包装，并指定特定的 traceId
wrapped = trace_task(process_data, trace_id="custom_trace_456")
result = await wrapped(data={"key": "value"}, timeout=10)
```

**特点：**
- ✅ 完全控制 traceId
- ✅ 适合跨服务调用场景
- ✅ 灵活且强大

---

### `schedule_trace_task` - 便捷调度方式

最便捷的方式，直接创建并调度任务，适合并发场景。

```python
from hub.utils.trace import schedule_trace_task

async def send_notification(user_id: str, message: str):
    logger.info(f"Sending notification to {user_id}")
    # ... 发送逻辑
    return True

# 方式 A：自动捕获当前 traceId
task = schedule_trace_task(
    send_notification,
    user_id="user123",
    message="Hello!"
)

# 方式 B：指定特定的 traceId
task_custom = schedule_trace_task(
    send_notification,
    trace_id="notification_trace_456",
    user_id="user456",
    message="World!"
)

# 等待任务完成
result = await task
result_custom = await task_custom

# 或者并发执行多个任务
results = await asyncio.gather(task, task_custom)
```

**特点：**
- ✅ 一步到位，直接返回 `asyncio.Task`
- ✅ 最适合并发场景
- ✅ 支持自定义 traceId
- ⚠️ 立即调度执行，无法延迟

---

## 典型使用场景

### 场景 1：FastAPI 路由中的后台任务

```python
from fastapi import FastAPI
from hub.utils.trace import schedule_trace_task, TraceIdLoggerAdapter
import logging

logger = TraceIdLoggerAdapter(logging.getLogger(__name__), {})
app = FastAPI()

async def heavy_computation(data: dict):
    """耗时计算任务"""
    logger.info(f"Starting heavy computation for {data}")
    await asyncio.sleep(5)
    result = {"computed": True}
    logger.info(f"Completed computation")
    return result

@app.post("/process")
async def process_request(data: dict):
    """API 路由：立即响应，后台处理"""
    logger.info(f"Received request: {data}")
    
    # 启动后台任务（自动继承当前请求的 traceId）
    background_task = schedule_trace_task(
        heavy_computation,
        data=data
    )
    
    # 立即返回，不等待后台任务
    return {
        "status": "accepted",
        "message": "Processing in background"
    }
```

**优势：** 
- 所有日志都带有相同的 traceId
- 可以通过 traceId 追踪整个请求链路（包括后台任务）

---

### 场景 2：并发处理多个任务

```python
from hub.utils.trace import schedule_trace_task

async def process_item(item_id: str):
    logger.info(f"Processing item {item_id}")
    await asyncio.sleep(1)
    return f"Result for {item_id}"

@app.post("/batch-process")
async def batch_process(items: list[str]):
    """批量处理：并发执行多个任务"""
    logger.info(f"Batch processing {len(items)} items")
    
    # 为每个项目创建独立的任务（共享同一个 traceId）
    tasks = [
        schedule_trace_task(process_item, item_id=item)
        for item in items
    ]
    
    # 并发执行所有任务
    results = await asyncio.gather(*tasks)
    
    return {"results": results}
```

---

### 场景 3：跨服务的 traceId 传递

```python
from hub.utils.trace import trace_task, get_trace_id
import httpx

async def call_external_service(data: dict, trace_id: str):
    """调用外部服务时传递 traceId"""
    headers = {"X-Trace-Id": trace_id}
    async with httpx.AsyncClient() as client:
        response = await client.post(
            "https://external-api.com/endpoint",
            json=data,
            headers=headers
        )
    return response.json()

@app.post("/proxy")
async def proxy_request(data: dict):
    """代理服务：将 traceId 传递给下游服务"""
    current_trace_id = get_trace_id()
    
    # 创建任务时使用当前 traceId
    wrapped = trace_task(
        call_external_service,
        trace_id=current_trace_id  # 显式传递
    )
    
    result = await wrapped(data=data, trace_id=current_trace_id)
    return result
```

---

### 场景 4：定时任务使用固定 traceId

```python
from hub.utils.trace import trace_task

@trace_task(trace_id="periodic_cleanup")
async def periodic_cleanup():
    """定期清理任务，使用固定的 traceId 便于过滤日志"""
    logger.info("Starting periodic cleanup")
    # ... 清理逻辑
    logger.info("Cleanup completed")

# 在定时器中调用
import asyncio
async def scheduler():
    while True:
        await periodic_cleanup()
        await asyncio.sleep(3600)  # 每小时执行一次
```

---

## 最佳实践

### ✅ 推荐做法

1. **在 FastAPI 路由中使用 `schedule_trace_task`**
   ```python
   # 后台任务不阻塞响应
   task = schedule_trace_task(background_func, arg1, arg2)
   return {"status": "accepted"}
   ```

2. **对于固定模式的后台任务使用装饰器**
   ```python
   @trace_task
   async def periodic_cleanup():
       logger.info("Running cleanup")
   ```

3. **需要自定义 traceId 时使用参数形式**
   ```python
   # 装饰器方式
   @trace_task(trace_id="custom_id")
   async def my_task():
       pass
   
   # 手动包装方式
   wrapped = trace_task(my_func, trace_id="custom_id")
   ```

4. **始终使用 `TraceIdLoggerAdapter`**
   ```python
   logger = TraceIdLoggerAdapter(logging.getLogger(__name__), {})
   ```

### ❌ 避免的做法

1. **不要手动设置 traceId**
   ```python
   # ❌ 错误：手动管理容易出错
   set_trace_id("manual_id")
   
   # ✅ 正确：使用包装器自动管理
   task = schedule_trace_task(func, trace_id="auto_managed")
   ```

2. **不要在包装器外直接使用 `asyncio.create_task`**
   ```python
   # ❌ 错误：会丢失 traceId 上下文
   asyncio.create_task(my_async_func())
   
   # ✅ 正确：使用包装器
   schedule_trace_task(my_async_func)
   ```

3. **不要忘记配置日志格式化器**
   ```python
   # ❌ 错误：日志中不会显示 traceId
   logging.basicConfig(format="%(levelname)s: %(message)s")
   
   # ✅ 正确：包含 traceId
   logging.basicConfig(
       format="%(asctime)s [%(trace_id)s] %(levelname)s: %(message)s"
   )
   ```

---

## 工作原理

```
┌─────────────────────────────────────────────────┐
│  HTTP Request (X-Trace-Id: abc12345)            │
│  ↓                                               │
│  TraceIdMiddleware                               │
│  - 提取或生成 traceId                            │
│  - set_trace_id("abc12345")                      │
│  ↓                                               │
│  FastAPI Route Handler                           │
│  - get_trace_id() → "abc12345"                   │
│  ↓                                               │
│  @trace_task 或 trace_task(func)                 │
│  - 捕获当前 traceId: "abc12345"                  │
│  - 创建包装函数                                   │
│  ↓                                               │
│  Async Task Execution                            │
│  - set_trace_id("abc12345")  ← 自动设置         │
│  - logger.info(...) → [abc12345] Processing...   │
│  - get_trace_id() → "abc12345"                   │
└─────────────────────────────────────────────────┘
```

**关键点：**
1. 中间件在请求开始时设置 traceId 到 `contextvars`
2. 装饰器/包装器在应用时捕获当前的 traceId 值
3. 异步任务执行时，包装器自动调用 `set_trace_id()` 恢复 traceId
4. 所有日志通过 `TraceIdLoggerAdapter` 自动包含 traceId

---

## API 参考

### `trace_task(func=None, *, trace_id=None)`

装饰器/工厂函数，为异步函数自动传递 traceId。

**参数：**
- `func`: 可选，要包装的异步函数（用于装饰器语法或手动包装）
- `trace_id`: 可选，要使用的 traceId（默认使用调用时的当前上下文）

**返回：**
- 如果 `func` 提供：返回包装后的异步函数
- 如果 `func` 为 None：返回一个装饰器函数

**示例：**
```python
# 装饰器（无参数）
@trace_task
async def task1():
    pass

# 装饰器（有参数）
@trace_task(trace_id="custom")
async def task2():
    pass

# 手动包装（无参数）
wrapped = trace_task(my_func)

# 手动包装（有参数）
wrapped = trace_task(my_func, trace_id="custom")
```

---

### `schedule_trace_task(coro_func, trace_id=None, *args, **kwargs)`

创建并调度带有 traceId 上下文的异步任务。

**参数：**
- `coro_func`: 异步函数
- `trace_id`: 可选，要使用的 traceId（默认使用当前上下文的）
- `*args`: 传递给异步函数的位置参数
- `**kwargs`: 传递给异步函数的关键字参数

**返回：**
- `asyncio.Task` 对象

**示例：**
```python
task = schedule_trace_task(my_func, arg1, key=value)
result = await task
```

---

## 运行示例

```bash
# 运行完整的使用示例
python examples/trace_aware_task_usage.py
```

示例输出：
```
2024-01-01 12:00:00 [abc12345] INFO: === Starting test with trace_id: abc12345 ===
2024-01-01 12:00:00 [abc12345] INFO: --- Test 1: Decorator (auto capture) ---
2024-01-01 12:00:00 [abc12345] INFO: Processing user user_001 in background task
2024-01-01 12:00:01 [abc12345] INFO: Completed processing for user user_001
...
```

所有日志都会显示相同的 `[abc12345]` traceId，证明 traceId 成功传递到了异步任务中。