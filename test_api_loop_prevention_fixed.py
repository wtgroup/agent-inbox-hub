#!/usr/bin/env python3
"""
测试 Hub 防循环 API 端点 - 使用合法账户名
"""
import requests
import json
import time

HUB_URL = "http://localhost:8080"

def test_self_chat_api():
    """测试自我对话API"""
    print("测试API 1: 自我对话检测")
    
    payload = {
        "from": "testagent",
        "to": "testagent",  # 发送给自己
        "content": "Hello myself"
    }
    
    try:
        resp = requests.post(f"{HUB_URL}/inbox/send", json=payload, timeout=5)
        if resp.status_code == 429 and "防循环检测" in resp.text:
            print(f"  ✓ 自我对话被正确拒绝: {resp.status_code}")
            error_data = resp.json()
            print(f"     错误信息: {error_data.get('detail', 'Unknown')}")
        else:
            print(f"  ✗ 预期429错误但得到: {resp.status_code}")
            print(f"     响应: {resp.text[:200]}")
    except Exception as e:
        print(f"  ✗ 请求失败: {e}")

def test_time_window_frequency_api():
    """测试时间窗口频率API"""
    print("\n测试API 2: 时间窗口频率检测")
    
    # 快速发送4条消息
    for i in range(4):
        payload = {
            "from": "agenta",
            "to": "agentb",
            "content": f"Message {i+1}"
        }
        
        try:
            resp = requests.post(f"{HUB_URL}/inbox/send", json=payload, timeout=5)
            if i < 3:
                if resp.status_code == 200:
                    print(f"  ✓ 消息 {i+1} 通过")
                    resp_data = resp.json()
                    print(f"     消息ID: {resp_data.get('id', 'Unknown')}")
                else:
                    print(f"  ✗ 消息 {i+1} 被错误拒绝: {resp.status_code}")
                    print(f"     响应: {resp.text[:200]}")
            else:
                if resp.status_code == 429 and "防循环检测" in resp.text:
                    print(f"  ✓ 第4条消息被正确拒绝: {resp.status_code}")
                    error_data = resp.json()
                    print(f"     错误信息: {error_data.get('detail', 'Unknown')}")
                else:
                    print(f"  ✗ 第4条消息应该被拒绝但: {resp.status_code}")
                    print(f"     响应: {resp.text[:200]}")
            
            time.sleep(0.1)  # 微小延迟
            
        except Exception as e:
            print(f"  ✗ 请求 {i+1} 失败: {e}")

def test_content_similarity_api():
    """测试内容相似性API"""
    print("\n测试API 3: 内容相似性检测")
    
    content = "这是一条重复的消息内容"
    
    for i in range(2):
        payload = {
            "from": "agentc",
            "to": "agentd",
            "content": content
        }
        
        try:
            resp = requests.post(f"{HUB_URL}/inbox/send", json=payload, timeout=5)
            if i == 0:
                if resp.status_code == 200:
                    print(f"  ✓ 第一条消息通过")
                else:
                    print(f"  ✗ 第一条消息被错误拒绝: {resp.status_code}")
                    print(f"     响应: {resp.text[:200]}")
            else:
                if resp.status_code == 429 and "防循环检测" in resp.text:
                    print(f"  ✓ 第二条相同内容被正确拒绝: {resp.status_code}")
                    error_data = resp.json()
                    print(f"     错误信息: {error_data.get('detail', 'Unknown')}")
                else:
                    print(f"  ✗ 第二条相同内容应该被拒绝但: {resp.status_code}")
                    print(f"     响应: {resp.text[:200]}")
                    
            time.sleep(0.1)
            
        except Exception as e:
            print(f"  ✗ 请求 {i+1} 失败: {e}")

def test_reply_chain_api():
    """测试回复链API"""
    print("\n测试API 4: 回复链深度检测")
    
    # 需要先发送一些消息来创建链
    first_msg_id = None
    last_msg_id = None
    
    # 发送第一条消息
    payload1 = {
        "from": "chaina",
        "to": "chainb",
        "content": "链消息 1"
    }
    
    try:
        resp = requests.post(f"{HUB_URL}/inbox/send", json=payload1, timeout=5)
        if resp.status_code == 200:
            first_msg_id = resp.json().get("id")
            print(f"  ✓ 链消息 1 发送成功, ID: {first_msg_id[:30]}...")
        else:
            print(f"  ✗ 链消息 1 发送失败: {resp.status_code}")
            return
    except Exception as e:
        print(f"  ✗ 链消息 1 请求失败: {e}")
        return
    
    # 等待一下，避免时间窗口检测干扰
    time.sleep(1)
    
    # 基于回复链发送消息
    for i in range(1, 6):  # 总共创建6条链（超过默认限制5）
        sender = "chainb" if i % 2 == 1 else "chaina"
        receiver = "chaina" if i % 2 == 1 else "chainb"
        
        payload = {
            "from": sender,
            "to": receiver,
            "content": f"链消息 {i+1}",
            "reply_to": last_msg_id if last_msg_id else first_msg_id
        }
        
        try:
            resp = requests.post(f"{HUB_URL}/inbox/send", json=payload, timeout=5)
            if i < 5:  # 前5条应该通过（包括第一条，深度1-5）
                if resp.status_code == 200:
                    last_msg_id = resp.json().get("id")
                    print(f"  ✓ 链消息 {i+1} 通过, 回复深度: {i}")
                else:
                    print(f"  ✗ 链消息 {i+1} 被错误拒绝: {resp.status_code}")
                    print(f"     响应: {resp.text[:200]}")
            else:
                # 第6条应该被拒绝（深度超过5）
                if resp.status_code == 429 and "防循环检测" in resp.text:
                    print(f"  ✓ 链消息 6 被正确拒绝（深度超过）: {resp.status_code}")
                    error_data = resp.json()
                    print(f"     错误信息: {error_data.get('detail', 'Unknown')}")
                else:
                    print(f"  ✗ 链消息 6 应该被拒绝但: {resp.status_code}")
                    print(f"     响应: {resp.text[:200]}")
            
            time.sleep(0.5)  # 避免时间窗口检测
            
        except Exception as e:
            print(f"  ✗ 链消息 {i+1} 请求失败: {e}")

def main():
    """运行所有API测试"""
    print("=" * 60)
    print("Hub 防循环 API 测试 (合法账户名)")
    print("=" * 60)
    
    # 先检查Hub是否在线
    try:
        resp = requests.get(f"{HUB_URL}/health", timeout=5)
        if resp.status_code == 200:
            print(f"Hub 状态: {resp.json()}")
        else:
            print(f"Hub 健康检查失败: {resp.status_code}")
            return
    except Exception as e:
        print(f"无法连接到 Hub: {e}")
        return
    
    # 运行测试
    test_self_chat_api()
    test_time_window_frequency_api()
    test_content_similarity_api()
    test_reply_chain_api()
    
    print("\n" + "=" * 60)
    print("API 测试完成!")
    print("=" * 60)

if __name__ == "__main__":
    main()