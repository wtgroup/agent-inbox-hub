"""
trace_task 单元测试
"""
import asyncio
import pytest
from hub.utils.trace import (
    get_trace_id,
    set_trace_id,
    trace_task,
    schedule_trace_task,
)


@pytest.mark.asyncio
async def test_trace_task_decorator_auto_capture():
    """测试装饰器自动捕获 traceId"""
    # 设置当前 traceId
    set_trace_id("test_trace_001")
    
    captured_trace_id = None
    
    @trace_task
    async def my_task():
        nonlocal captured_trace_id
        captured_trace_id = get_trace_id()
        return "done"
    
    result = await my_task()
    
    assert result == "done"
    assert captured_trace_id == "test_trace_001"


@pytest.mark.asyncio
async def test_trace_task_decorator_with_custom_trace_id():
    """测试装饰器使用自定义 traceId"""
    # 设置当前 traceId
    set_trace_id("original_trace")
    
    captured_trace_id = None
    
    @trace_task(trace_id="custom_trace_999")
    async def my_task():
        nonlocal captured_trace_id
        captured_trace_id = get_trace_id()
        return "done"
    
    result = await my_task()
    
    assert result == "done"
    # 应该使用装饰器指定的 traceId，而不是当前的
    assert captured_trace_id == "custom_trace_999"


@pytest.mark.asyncio
async def test_trace_task_manual_wrap_auto_capture():
    """测试手动包装自动捕获 traceId"""
    # 设置当前 traceId
    set_trace_id("test_trace_002")
    
    captured_trace_id = None
    
    async def my_task(value: int):
        nonlocal captured_trace_id
        captured_trace_id = get_trace_id()
        return value * 2
    
    wrapped = trace_task(my_task)
    result = await wrapped(21)
    
    assert result == 42
    assert captured_trace_id == "test_trace_002"


@pytest.mark.asyncio
async def test_trace_task_manual_wrap_with_custom_trace_id():
    """测试手动包装使用自定义 traceId"""
    # 设置当前 traceId
    set_trace_id("original_trace")
    
    captured_trace_id = None
    
    async def my_task(message: str):
        nonlocal captured_trace_id
        captured_trace_id = get_trace_id()
        return f"Processed: {message}"
    
    wrapped = trace_task(my_task, trace_id="manual_custom_trace")
    result = await wrapped("hello")
    
    assert result == "Processed: hello"
    assert captured_trace_id == "manual_custom_trace"


@pytest.mark.asyncio
async def test_schedule_trace_task_auto_capture():
    """测试 schedule_trace_task 自动捕获 traceId"""
    # 设置当前 traceId
    set_trace_id("test_trace_003")
    
    captured_trace_id = None
    
    async def my_task(delay: float):
        nonlocal captured_trace_id
        await asyncio.sleep(delay)
        captured_trace_id = get_trace_id()
        return "scheduled_done"
    
    task = schedule_trace_task(my_task, delay=0.1)
    result = await task
    
    assert result == "scheduled_done"
    assert captured_trace_id == "test_trace_003"


@pytest.mark.asyncio
async def test_schedule_trace_task_with_custom_trace_id():
    """测试 schedule_trace_task 使用自定义 traceId"""
    # 设置当前 traceId
    set_trace_id("original_trace")
    
    captured_trace_id = None
    
    async def my_task(value: str):
        nonlocal captured_trace_id
        captured_trace_id = get_trace_id()
        return value
    
    task = schedule_trace_task(
        my_task,
        trace_id="schedule_custom_trace",
        value="test_value"
    )
    result = await task
    
    assert result == "test_value"
    assert captured_trace_id == "schedule_custom_trace"


@pytest.mark.asyncio
async def test_concurrent_tasks_with_same_trace_id():
    """测试并发任务共享同一个 traceId"""
    set_trace_id("concurrent_trace")
    
    captured_trace_ids = []
    
    async def worker(worker_id: int):
        nonlocal captured_trace_ids
        await asyncio.sleep(0.1)
        captured_trace_ids.append(get_trace_id())
        return worker_id
    
    # 创建多个并发任务
    tasks = [
        schedule_trace_task(worker, worker_id=i)
        for i in range(5)
    ]
    
    results = await asyncio.gather(*tasks)
    
    # 所有任务都应该有相同的 traceId
    assert len(results) == 5
    assert all(tid == "concurrent_trace" for tid in captured_trace_ids)


@pytest.mark.asyncio
async def test_nested_trace_tasks():
    """测试嵌套的 trace_task"""
    set_trace_id("outer_trace")
    
    outer_trace_id = None
    inner_trace_id = None
    
    @trace_task
    async def inner_task():
        nonlocal inner_trace_id
        inner_trace_id = get_trace_id()
        return "inner_result"
    
    @trace_task
    async def outer_task():
        nonlocal outer_trace_id
        outer_trace_id = get_trace_id()
        result = await inner_task()
        return f"outer_{result}"
    
    result = await outer_task()
    
    assert result == "outer_inner_result"
    assert outer_trace_id == "outer_trace"
    assert inner_trace_id == "outer_trace"  # 应该继承外层的 traceId


if __name__ == "__main__":
    # 运行测试
    pytest.main([__file__, "-v"])
