#!/usr/bin/env python3
"""
防循环机制测试脚本
测试 LoopPreventionService 的各项检测功能
"""
import sys
import os
import time
from pathlib import Path

# 添加项目路径
project_root = Path("/mnt/fnnas/Team/Public/agent-inbox-hub")
sys.path.insert(0, str(project_root))

from hub.services.loop_prevention import LoopPreventionService, LoopPreventionConfig
from hub.models.message import Message, MessageStatus


def create_test_message(sender="agent_a", receiver="agent_b", content="Hello", reply_to=None):
    """创建测试消息"""
    import time as t
    msg_id = f"{sender}@{receiver}-{int(t.time()*1000)}-001"
    return Message(
        id=msg_id,
        sender=sender,
        receiver=receiver,
        content=content,
        reply_to=reply_to,
        status=MessageStatus.PENDING
    )


def test_self_chat():
    """测试自我对话检测"""
    print("测试1: 自我对话检测")
    config = LoopPreventionConfig()
    service = LoopPreventionService(config)
    
    # 创建meta目录
    meta_dir = project_root / ".meta"
    meta_dir.mkdir(exist_ok=True)
    
    # 测试自我对话
    msg = create_test_message(sender="agent_a", receiver="agent_a", content="Hello myself")
    ok, error = service.validate_message(msg, meta_dir)
    
    if not ok and "不能发送消息给自己" in error:
        print("  ✓ 自我对话被正确拒绝")
    else:
        print(f"  ✗ 自我对话检测失败: ok={ok}, error={error}")
    
    # 测试正常对话
    msg = create_test_message(sender="agent_a", receiver="agent_b", content="Hello")
    ok, error = service.validate_message(msg, meta_dir)
    if ok:
        print("  ✓ 正常对话通过")
    else:
        print(f"  ✗ 正常对话被错误拒绝: {error}")


def test_time_window_frequency():
    """测试时间窗口频率检测"""
    print("\n测试2: 时间窗口频率检测")
    config = LoopPreventionConfig(
        time_window_seconds=5,  # 缩短时间窗口方便测试
        max_messages_per_window=3
    )
    service = LoopPreventionService(config)
    
    meta_dir = project_root / ".meta"
    
    # 模拟快速发送4条消息
    for i in range(4):
        msg = create_test_message(
            sender="agent_a",
            receiver="agent_b",
            content=f"Message {i+1}"
        )
        ok, error = service.validate_message(msg, meta_dir)
        
        if i < 3:
            if ok:
                print(f"  ✓ 消息 {i+1} 通过")
            else:
                print(f"  ✗ 消息 {i+1} 被错误拒绝: {error}")
        else:
            if not ok and "时间窗口内消息过多" in error:
                print(f"  ✓ 第4条消息被正确拒绝: {error}")
            else:
                print(f"  ✗ 第4条消息应该被拒绝但: ok={ok}, error={error}")
        
        time.sleep(0.1)  # 微小延迟


def test_content_similarity():
    """测试内容相似性检测"""
    print("\n测试3: 内容相似性检测")
    config = LoopPreventionConfig()
    service = LoopPreventionService(config)
    
    meta_dir = project_root / ".meta"
    
    # 发送相同内容两次
    content = "相同的消息内容"
    for i in range(2):
        msg = create_test_message(
            sender="agent_a",
            receiver="agent_b",
            content=content
        )
        ok, error = service.validate_message(msg, meta_dir)
        
        if i == 0:
            if ok:
                print(f"  ✓ 第一条消息通过")
            else:
                print(f"  ✗ 第一条消息被错误拒绝: {error}")
        else:
            if not ok and "检测到重复或相似内容" in error:
                print(f"  ✓ 第二条相同内容被正确拒绝: {error}")
            else:
                print(f"  ✗ 第二条相同内容应该被拒绝但: ok={ok}, error={error}")


def test_reply_chain_depth():
    """测试回复链深度检测"""
    print("\n测试4: 回复链深度检测")
    
    # 创建测试消息目录
    meta_dir = project_root / ".meta"
    messages_dir = meta_dir / "messages"
    messages_dir.mkdir(parents=True, exist_ok=True)
    
    # 清理测试文件
    for f in messages_dir.glob("*.json"):
        f.unlink()
    
    config = LoopPreventionConfig(max_reply_chain_depth=3)
    service = LoopPreventionService(config)
    
    # 模拟创建回复链
    chain_ids = []
    for i in range(4):  # 创建4条链的消息
        sender = "agent_a" if i % 2 == 0 else "agent_b"
        receiver = "agent_b" if i % 2 == 0 else "agent_a"
        reply_to = chain_ids[-1] if chain_ids else None
        
        msg = create_test_message(
            sender=sender,
            receiver=receiver,
            content=f"Chain message {i+1}",
            reply_to=reply_to
        )
        chain_ids.append(msg.id)
        
        # 创建模拟的消息文件
        msg_file = messages_dir / f"{msg.id}.json"
        msg_data = {
            "id": msg.id,
            "from": msg.sender,
            "to": msg.receiver,
            "content": msg.content,
            "reply_to": msg.reply_to,
            "status": "pending"
        }
        import json
        with open(msg_file, 'w') as f:
            json.dump(msg_data, f)
        
        # 测试验证
        ok, error = service.validate_message(msg, meta_dir)
        
        if i < 3:
            if ok:
                print(f"  ✓ 链深度 {i+1} 通过")
            else:
                print(f"  ✗ 链深度 {i+1} 被错误拒绝: {error}")
        else:
            if not ok and "回复链深度" in error and "超过限制" in error:
                print(f"  ✓ 链深度 4 被正确拒绝: {error}")
            else:
                print(f"  ✗ 链深度 4 应该被拒绝但: ok={ok}, error={error}")


def test_conversation_key():
    """测试对话键生成（双向对话识别）"""
    print("\n测试5: 对话键双向识别")
    config = LoopPreventionConfig()
    service = LoopPreventionService(config)
    
    # 测试对话键生成
    key1 = service._get_conversation_key("agent_a", "agent_b")
    key2 = service._get_conversation_key("agent_b", "agent_a")
    
    if key1 == key2:
        print(f"  ✓ 双向对话识别正确: {key1} == {key2}")
    else:
        print(f"  ✗ 双向对话识别失败: {key1} != {key2}")


def main():
    """运行所有测试"""
    print("=" * 60)
    print("防循环机制测试")
    print("=" * 60)
    
    # 运行所有测试
    test_self_chat()
    test_time_window_frequency()
    test_content_similarity()
    test_reply_chain_depth()
    test_conversation_key()
    
    print("\n" + "=" * 60)
    print("测试完成!")
    print("=" * 60)


if __name__ == "__main__":
    main()