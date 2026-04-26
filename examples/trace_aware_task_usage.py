"""
trace_task 使用示例

演示如何在异步任务中自动传递 traceId
"""
import asyncio
import logging
from hub.utils.trace import (
    get_trace_id,
    set_trace_id,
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


# ============================================================================
# 方式1：使用装饰器（推荐用于固定的后台任务）
# ============================================================================

@trace_task
async def background_task_decorator(user_id: str):
    """
    使用 @trace_task 装饰器
    自动继承调用者的 traceId
    """
    logger.info(f"Processing user {user_id} in background task")
    await asyncio.sleep(1)
    logger.info(f"Completed processing for user {user_id}")
    return f"Result for {user_id}"


# ============================================================================
# 方式2：使用装饰器并指定 traceId
# ============================================================================

@trace_task(trace_id="custom_trace_999")
async def background_task_custom_trace(task_name: str):
    """
    使用 @trace_task(trace_id="xxx") 装饰器
    使用指定的 traceId，而不是调用者的
    """
    logger.info(f"Task '{task_name}' with custom traceId")
    await asyncio.sleep(0.5)
    logger.info(f"Task '{task_name}' completed")
    return f"Result from {task_name}"


# ============================================================================
# 方式3：手动包装（自动捕获当前 traceId）
# ============================================================================

async def background_task_manual(task_name: str, delay: float = 1.0):
    """
    普通的异步函数，将被包装后执行
    """
    logger.info(f"Task '{task_name}' started with delay {delay}s")
    await asyncio.sleep(delay)
    logger.info(f"Task '{task_name}' completed")
    return f"Result from {task_name}"


# ============================================================================
# 方式4：手动包装并指定 traceId
# ============================================================================

async def background_task_manual_custom(message: str):
    """
    普通的异步函数，将被包装并指定 traceId
    """
    logger.info(f"Manual custom task: {message}")
    await asyncio.sleep(0.5)
    logger.info(f"Manual custom task finished: {message}")
    return message


# ============================================================================
# 主测试函数
# ============================================================================

async def main():
    """演示所有四种方式的使用"""
    
    # 设置一个模拟的请求 traceId
    request_trace_id = "abc12345"
    set_trace_id(request_trace_id)
    logger.info(f"=== Starting test with trace_id: {request_trace_id} ===\n")
    
    # ------------------------------------------------------------------------
    # 测试方式1：装饰器（自动捕获）
    # ------------------------------------------------------------------------
    logger.info("--- Test 1: Decorator (auto capture) ---")
    result1 = await background_task_decorator("user_001")
    logger.info(f"Decorator result: {result1}\n")
    
    # ------------------------------------------------------------------------
    # 测试方式2：装饰器（指定 traceId）
    # ------------------------------------------------------------------------
    logger.info("--- Test 2: Decorator (custom trace_id) ---")
    result2 = await background_task_custom_trace("custom_task")
    logger.info(f"Custom decorator result: {result2}\n")
    
    # ------------------------------------------------------------------------
    # 测试方式3：手动包装（自动捕获）
    # ------------------------------------------------------------------------
    logger.info("--- Test 3: Manual wrap (auto capture) ---")
    wrapped_task = trace_task(background_task_manual)
    result3 = await wrapped_task(task_name="manual_auto", delay=0.8)
    logger.info(f"Manual auto result: {result3}\n")
    
    # ------------------------------------------------------------------------
    # 测试方式4：手动包装（指定 traceId）
    # ------------------------------------------------------------------------
    logger.info("--- Test 4: Manual wrap (custom trace_id) ---")
    wrapped_custom = trace_task(
        background_task_manual_custom,
        trace_id="xyz98765"
    )
    result4 = await wrapped_custom(message="manual_custom")
    logger.info(f"Manual custom result: {result4}\n")
    
    # ------------------------------------------------------------------------
    # 测试方式5：便捷调度（并发执行）
    # ------------------------------------------------------------------------
    logger.info("--- Test 5: Schedule (concurrent) ---")
    task_a = schedule_trace_task(
        background_task_manual,
        task_name="scheduled_a",
        delay=0.6
    )
    task_b = schedule_trace_task(
        background_task_manual,
        task_name="scheduled_b",
        delay=0.7
    )
    task_c = schedule_trace_task(
        background_task_manual_custom,
        trace_id="def11111",  # 自定义 traceId
        message="scheduled_c"
    )
    
    # 等待所有任务完成
    results = await asyncio.gather(task_a, task_b, task_c)
    logger.info(f"Scheduled results: {results}\n")
    
    # ------------------------------------------------------------------------
    # 测试在 FastAPI 路由中的典型用法
    # ------------------------------------------------------------------------
    logger.info("--- Test 6: Typical FastAPI route scenario ---")
    
    async def process_message_route(message: str):
        """模拟 FastAPI 路由函数"""
        logger.info(f"Route received message: {message}")
        
        # 启动后台任务处理（不阻塞响应）
        background_task = schedule_trace_task(
            background_task_manual_custom,
            message=f"Background: {message}"
        )
        
        # 立即返回响应
        return {"status": "accepted", "task_id": id(background_task)}
    
    response = await process_message_route("Hello World")
    logger.info(f"Route response: {response}")
    
    # 等待后台任务完成（实际场景中可能不需要等）
    await asyncio.sleep(1)
    
    logger.info("\n=== All tests completed ===")


if __name__ == "__main__":
    asyncio.run(main())
