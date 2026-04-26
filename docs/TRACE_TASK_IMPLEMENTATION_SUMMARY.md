# TraceId Task Wrapper 实现总结

## 概述

实现了 `trace_task` 工具，用于在异步任务中自动传递 traceId，确保整个请求链路的可追踪性。

## 核心改进

### 1. 优化的 traceId 捕获时机

**之前的问题：**
```python
# ❌ 每次调用时都捕获，可能不是预期的行为
async def wrapper(*args, **kwargs):
    parent_trace_id = get_trace_id()  # 运行时才捕获
    set_trace_id(parent_trace_id)
    return await func(*args, **kwargs)
```

**现在的实现：**
```python
# ✅ 装饰器应用时就确定 traceId
def decorator(coro_func, fixed_trace_id=None):
    if fixed_trace_id is not None:
        task_trace_id = fixed_trace_id  # 装饰时指定
    else:
        task_trace_id = get_trace_id()  # 装饰时捕获当前上下文
    
    async def wrapper(*args, **kwargs):
        set_trace_id(task_trace_id)  # 执行时使用已确定的 traceId
        return await coro_func(*args, **kwargs)
    
    return wrapper
```

**优势：**
- traceId 在装饰/包装时就确定了，不会因为后续上下文变化而改变
- 更符合预期行为：装饰时的上下文决定了任务的 traceId

---

### 2. 统一的代码复用

**之前的问题：**
- 装饰器和手动包装是两套独立的实现
- 代码重复，维护困难

**现在的实现：**
```python
def trace_task(func=None, *, trace_id=None):
    """统一的入口，支持所有用法"""
    
    def decorator(coro_func, fixed_trace_id=None):
        """内部装饰器实现 - 唯一的核心逻辑"""
        @functools.wraps(coro_func)
        async def wrapper(*args, **kwargs):
            if fixed_trace_id is not None:
                task_trace_id = fixed_trace_id
            else:
                task_trace_id = get_trace_id()
            
            set_trace_id(task_trace_id)
            return await coro_func(*args, **kwargs)
        
        return wrapper
    
    # 智能判断调用方式
    if func is not None:
        # 直接装饰/包装
        return decorator(func, fixed_trace_id=None)
    else:
        # 返回装饰器（等待被应用）
        return lambda f: decorator(f, fixed_trace_id=trace_id)
```

**支持的四种用法：**
1. `@trace_task` - 装饰器（自动捕获）
2. `@trace_task(trace_id="xxx")` - 装饰器（指定 traceId）
3. `trace_task(func)` - 手动包装（自动捕获）
4. `trace_task(func, trace_id="xxx")` - 手动包装（指定 traceId）

**优势：**
- 单一核心逻辑，易于维护
- 所有用法共享相同的实现
- 减少代码重复和潜在 bug

---

### 3. 简化的 API 命名

**之前的命名：**
- `trace_aware_task` - 太长
- `create_trace_aware_task` - 太长
- `schedule_trace_aware_task` - 太长

**现在的命名：**
- `trace_task` - 简洁明了
- `schedule_trace_task` - 便捷调度

**对比：**
```python
# ❌ 之前：冗长
from hub.utils.trace import trace_aware_task, create_trace_aware_task, schedule_trace_aware_task

@trace_aware_task
async def my_task():
    pass

wrapped = create_trace_aware_task(my_func, trace_id="xxx")
task = schedule_trace_aware_task(my_func, arg1)

# ✅ 现在：简洁
from hub.utils.trace import trace_task, schedule_trace_task

@trace_task
async def my_task():
    pass

wrapped = trace_task(my_func, trace_id="xxx")
task = schedule_trace_task(my_func, arg1)
```

---

## 文件结构

```
agent-inbox-hub/
├── hub/
│   └── utils/
│       ├── trace.py                    # 核心实现
│       │   ├── trace_task()            # 统一的装饰器/包装器
│       │   ├── schedule_trace_task()   # 便捷调度函数
│       │   ├── get_trace_id()          # 获取当前 traceId
│       │   ├── set_trace_id()          # 设置 traceId
│       │   └── TraceIdMiddleware       # FastAPI 中间件
│       └── __init__.py                 # 导出公共 API
├── examples/
│   └── trace_aware_task_usage.py       # 完整使用示例
├── tests/
│   └── test_trace_task.py              # 单元测试
└── docs/
    └── TRACE_AWARE_TASK_GUIDE.md       # 详细使用文档
```

---

## 关键特性

### 1. 自动 traceId 传递
```python
@trace_task
async def background_task():
    # 自动继承父线程的 traceId
    logger.info("Processing...")  # [abc12345] Processing...
```

### 2. 自定义 traceId 支持
```python
@trace_task(trace_id="custom_id")
async def independent_task():
    # 使用指定的 traceId
    logger.info("Independent task")  # [custom_id] Independent task
```

### 3. 并发任务支持
```python
tasks = [
    schedule_trace_task(worker, worker_id=i)
    for i in range(10)
]
results = await asyncio.gather(*tasks)
```

### 4. 嵌套任务支持
```python
@trace_task
async def outer():
    result = await inner()  # inner 自动继承 outer 的 traceId
    return result

@trace_task
async def inner():
    return "done"
```

---

## 使用场景

### 场景 1：FastAPI 后台任务
```python
@app.post("/process")
async def process(data: dict):
    # 不阻塞响应
    schedule_trace_task(heavy_computation, data=data)
    return {"status": "accepted"}
```

### 场景 2：批量处理
```python
@app.post("/batch")
async def batch(items: list):
    tasks = [
        schedule_trace_task(process_item, item=item)
        for item in items
    ]
    results = await asyncio.gather(*tasks)
    return {"results": results}
```

### 场景 3：定时任务
```python
@trace_task(trace_id="cleanup")
async def periodic_cleanup():
    logger.info("Running cleanup")
    # ... 清理逻辑
```

### 场景 4：跨服务调用
```python
wrapped = trace_task(call_external_api, trace_id=current_trace_id)
result = await wrapped(url, data)
```

---

## 测试覆盖

运行测试：
```bash
pytest tests/test_trace_task.py -v
```

测试用例包括：
- ✅ 装饰器自动捕获
- ✅ 装饰器自定义 traceId
- ✅ 手动包装自动捕获
- ✅ 手动包装自定义 traceId
- ✅ 调度任务自动捕获
- ✅ 调度任务自定义 traceId
- ✅ 并发任务共享 traceId
- ✅ 嵌套任务继承

---

## 性能考虑

- **零运行时开销**：traceId 在装饰时就确定了，没有额外的查找开销
- **轻量级**：只涉及 contextvars 的设置和读取
- **无阻塞**：不影响异步任务的并发性能

---

## 最佳实践

1. **优先使用 `schedule_trace_task`** 用于后台任务
2. **使用装饰器** 用于固定的任务函数
3. **始终使用 `TraceIdLoggerAdapter`** 记录日志
4. **避免手动调用 `set_trace_id()`**，让包装器自动管理

---

## 迁移指南

如果你之前使用了旧的 API：

```python
# 旧代码
from hub.utils.trace import trace_aware_task, create_trace_aware_task, schedule_trace_aware_task

@trace_aware_task
async def old_task():
    pass

wrapped = create_trace_aware_task(my_func, trace_id="xxx")
task = schedule_trace_aware_task(my_func, arg1)

# 新代码
from hub.utils.trace import trace_task, schedule_trace_task

@trace_task
async def new_task():
    pass

wrapped = trace_task(my_func, trace_id="xxx")
task = schedule_trace_task(my_func, arg1)
```

只需替换导入和函数名，用法完全相同！
