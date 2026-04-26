#!/usr/bin/env python3
"""
防循环机制测试脚本 - 修复回复链深度测试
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


def test_reply_chain_depth_fixed():
    """修复后的回复链深度测试"""
    print("\n测试4（修复）: 回复链深度检测")
    
    # 创建测试消息目录
    meta_dir = project_root / ".meta"
    messages_dir = meta_dir / "messages"
    messages_dir.mkdir(parents=True, exist_ok=True)
    
    # 清理测试文件
    for f in messages_dir.glob("*.json"):
        f.unlink()
    
    # 禁用时间窗口检测，专注测试回复链深度
    config = LoopPreventionConfig(
        max_reply_chain_depth=3,
        time_window_seconds=0,  # 设为0禁用时间窗口检测
        enable_content_similarity_check=False  # 禁用内容相似性检测
    )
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
        
        # 测试验证 - 使用检查回复链深度的专用方法
        # 注意：这里我们直接调用check_message_chain_depth，避免其他检测干扰
        ok, depth, error = service.check_message_chain_depth(msg.reply_to, meta_dir)
        
        if i < 3:
            if ok:
                print(f"  ✓ 链深度 {i+1} 通过 (深度: {depth})")
            else:
                print(f"  ✗ 链深度 {i+1} 被错误拒绝: {error}")
        else:
            if not ok and "回复链深度" in error and "超过限制" in error:
                print(f"  ✓ 链深度 4 被正确拒绝: {error}")
            else:
                print(f"  ✗ 链深度 4 应该被拒绝但: ok={ok}, depth={depth}, error={error}")


def main():
    """运行测试"""
    print("=" * 60)
    print("防循环机制测试 - 修复回复链深度")
    print("=" * 60)
    
    test_reply_chain_depth_fixed()
    
    print("\n" + "=" * 60)
    print("测试完成!")
    print("=" * 60)


if __name__ == "__main__":
    main()