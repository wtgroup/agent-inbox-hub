# trace_task 快速参考

## 导入

```python
from hub.utils.trace import trace_task, schedule_trace_task
```

---

## 基本用法

### 1️⃣ 装饰器 - 自动捕获
```python
@trace_task
async def my_task(arg1, arg2):
    logger.info("Processing...")  # 自动使用父线程的 traceId
    return result
```

### 2️⃣ 装饰器 - 指定 traceId
```python
@trace_task(trace_id="custom_id")
async def my_task(arg1, arg2):
    logger.info("Processing...")  # 使用 "custom_id"
    return result
```

### 3️⃣ 手动包装 - 自动捕获
```python
async def my_task(arg1, arg2):
    logger.info("Processing...")
    return result

wrapped = trace_task(my_task)
result = await wrapped(arg1, arg2)
```

### 4️⃣ 手动包装 - 指定 traceId
```python
wrapped = trace_task(my_task, trace_id="custom_id")
result = await wrapped(arg1, arg2)
```

### 5️⃣ 便捷调度 - 自动捕获
```python
task = schedule_trace_task(my_task, arg1, arg2)
result = await task
```

### 6️⃣ 便捷调度 - 指定 traceId
```python
task = schedule_trace_task(my_task, trace_id="custom_id", arg1, arg2)
result = await task
```

---

## 常见场景

### FastAPI 后台任务
```python
@app.post("/process")
async def process(data: dict):
    schedule_trace_task(heavy_work, data=data)
    return {"status": "accepted"}
```

### 并发执行
```python
tasks = [
    schedule_trace_task(worker, item=item)
    for item in items
]
results = await asyncio.gather(*tasks)
```

### 定时任务
```python
@trace_task(trace_id="cleanup")
async def periodic_cleanup():
    logger.info("Running cleanup")
```

---

## 日志配置

```python
import logging
from hub.utils.trace import TraceIdLoggerAdapter

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(trace_id)s] %(levelname)s: %(message)s"
)

logger = TraceIdLoggerAdapter(logging.getLogger(__name__), {})
```

---

## API 速查

| 函数 | 用途 | 返回 |
|------|------|------|
| `trace_task(func)` | 包装异步函数 | 包装后的异步函数 |
| `trace_task(func, trace_id="xxx")` | 包装并指定 traceId | 包装后的异步函数 |
| `@trace_task` | 装饰器（自动捕获） | - |
| `@trace_task(trace_id="xxx")` | 装饰器（指定 traceId） | - |
| `schedule_trace_task(func, ...)` | 创建并调度任务 | `asyncio.Task` |
| `get_trace_id()` | 获取当前 traceId | `str` |
| `set_trace_id(tid)` | 设置 traceId | `None` |

---

## 注意事项

✅ **推荐：**
- 使用 `schedule_trace_task` 进行后台任务
- 使用装饰器用于固定任务函数
- 始终使用 `TraceIdLoggerAdapter`

❌ **避免：**
- 手动调用 `set_trace_id()`
- 直接使用 `asyncio.create_task()`（会丢失 traceId）
- 忘记配置日志格式化器

---

## 完整示例

```python
import asyncio
import logging
from hub.utils.trace import (
    trace_task,
    schedule_trace_task,
    TraceIdLoggerAdapter,
)

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(trace_id)s] %(levelname)s: %(message)s"
)
logger = TraceIdLoggerAdapter(logging.getLogger(__name__), {})

# 定义任务
@trace_task
async def background_work(user_id: str):
    logger.info(f"Processing user {user_id}")
    await asyncio.sleep(1)
    return f"Done: {user_id}"

# 主函数
async def main():
    # 方式1：直接调用
    result = await background_work("user123")
    
    # 方式2：并发调度
    tasks = [
        schedule_trace_task(background_work, user_id=f"user{i}")
        for i in range(5)
    ]
    results = await asyncio.gather(*tasks)
    
    print(results)

if __name__ == "__main__":
    asyncio.run(main())
```
