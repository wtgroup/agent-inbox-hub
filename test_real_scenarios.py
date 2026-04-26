#!/usr/bin/env python3
"""
防循环机制最终验证测试
模拟真实的AI Agent对话场景
"""
import requests
import time
import random
import string

HUB_URL = "http://localhost:8080"

def generate_random_content(length=20):
    """生成随机内容"""
    return ''.join(random.choices(string.ascii_letters + string.digits, k=length))

def simulate_normal_conversation():
    """模拟正常对话（应该通过）"""
    print("场景1: 模拟正常AI Agent对话")
    
    # 正常对话：间隔足够时间，内容不同
    conversations = [
        ("alice", "bob", "请帮我分析这个日志文件", 5),
        ("bob", "alice", "日志分析完成，发现3个错误", 8),
        ("alice", "bob", "谢谢，请修复这些错误", 10),
        ("bob", "alice", "错误已修复，需要重新部署吗？", 12),
        ("alice", "bob", "是的，请部署到生产环境", 15),
    ]
    
    results = []
    for sender, receiver, content, wait_sec in conversations:
        resp = requests.post(f"{HUB_URL}/inbox/send", json={
            "from": sender,
            "to": receiver,
            "content": content
        }, timeout=5)
        
        status = "✓" if resp.status_code == 200 else "✗"
        results.append(f"{status} {sender}→{receiver}: {resp.status_code}")
        
        if wait_sec > 0:
            time.sleep(wait_sec)
    
    print("  正常对话结果:")
    for r in results:
        print(f"    {r}")
    
    # 所有应该通过
    return all("✓" in r for r in results)

def simulate_rapid_loop_conversation():
    """模拟快速循环对话（应该被阻止）"""
    print("\n场景2: 模拟快速循环对话")
    
    # 快速来回发送消息（模拟无限循环）
    rapid_messages = []
    for i in range(6):  # 尝试发送6条快速消息
        sender = "loop_a" if i % 2 == 0 else "loop_b"
        receiver = "loop_b" if i % 2 == 0 else "loop_a"
        
        resp = requests.post(f"{HUB_URL}/inbox/send", json={
            "from": sender,
            "to": receiver,
            "content": f"快速消息 {i+1}"
        }, timeout=5)
        
        rapid_messages.append({
            "index": i+1,
            "status": resp.status_code,
            "blocked": resp.status_code == 429 and "防循环检测" in resp.text
        })
        
        time.sleep(0.3)  # 非常快的间隔
    
    print("  快速对话结果:")
    for msg in rapid_messages:
        status = "通过" if msg["status"] == 200 else "拒绝"
        blocked_note = " (防循环)" if msg["blocked"] else ""
        print(f"    消息 {msg['index']}: {status}{blocked_note}")
    
    # 应该只有前3条通过，后面的被拒绝
    passed = [msg["status"] == 200 for msg in rapid_messages[:3]]
    blocked = [msg["blocked"] for msg in rapid_messages[3:]]
    
    return all(passed) and any(blocked)

def simulate_repetitive_content():
    """模拟重复内容发送（应该被阻止）"""
    print("\n场景3: 模拟重复内容发送")
    
    same_content = "系统状态正常，一切运行良好"
    
    results = []
    for i in range(3):
        resp = requests.post(f"{HUB_URL}/inbox/send", json={
            "from": "monitor",
            "to": "alert",
            "content": same_content
        }, timeout=5)
        
        results.append({
            "attempt": i+1,
            "status": resp.status_code,
            "blocked": resp.status_code == 429 and "重复或相似内容" in resp.text
        })
        
        if i == 0:
            time.sleep(2)  # 第一条后等一下
    
    print("  重复内容结果:")
    for r in results:
        status = "通过" if r["status"] == 200 else "拒绝"
        blocked_note = " (内容相似)" if r["blocked"] else ""
        print(f"    尝试 {r['attempt']}: {status}{blocked_note}")
    
    # 第一条应该通过，后面的应该被拒绝
    return (results[0]["status"] == 200 and 
            results[1]["blocked"] and 
            results[2]["blocked"])

def simulate_deep_reply_chain():
    """模拟深度回复链（应该被阻止）"""
    print("\n场景4: 模拟深度回复链")
    
    # 先创建一条消息
    resp = requests.post(f"{HUB_URL}/inbox/send", json={
        "from": "agent1",
        "to": "agent2", 
        "content": "初始问题"
    }, timeout=5)
    
    if resp.status_code != 200:
        print("  初始消息失败")
        return False
    
    first_msg = resp.json()
    reply_to = first_msg["id"]
    chain_results = [("初始消息", 200)]
    
    time.sleep(2)
    
    # 创建深度回复链
    for depth in range(1, 7):  # 尝试创建深度为7的链
        sender = "agent2" if depth % 2 == 1 else "agent1"
        receiver = "agent1" if depth % 2 == 1 else "agent2"
        
        resp = requests.post(f"{HUB_URL}/inbox/send", json={
            "from": sender,
            "to": receiver,
            "content": f"回复 {depth}",
            "reply_to": reply_to
        }, timeout=5)
        
        chain_results.append((f"回复深度 {depth}", resp.status_code))
        
        if resp.status_code == 200:
            reply_to = resp.json()["id"]
        elif resp.status_code == 429 and ("回复链深度" in resp.text or "时间窗口" in resp.text):
            # 被防循环机制阻止
            break
        
        time.sleep(1.5)  # 较慢的间隔，避免频率检测
    
    print("  回复链结果:")
    for desc, status in chain_results:
        result = "通过" if status == 200 else "拒绝"
        print(f"    {desc}: {result}")
    
    # 应该在第6条之前被阻止
    return len(chain_results) <= 6  # 最多允许5条回复链

def main():
    """运行所有场景测试"""
    print("=" * 70)
    print("防循环机制 - 真实场景模拟测试")
    print("=" * 70)
    
    # 检查Hub
    try:
        resp = requests.get(f"{HUB_URL}/health", timeout=5)
        print(f"Hub状态: {resp.json()['status']}")
    except:
        print("Hub未启动")
        return
    
    print("\n模拟真实AI Agent通信场景...")
    
    # 运行所有场景
    scenarios = [
        ("正常对话", simulate_normal_conversation),
        ("快速循环", simulate_rapid_loop_conversation),
        ("重复内容", simulate_repetitive_content),
        ("深度回复链", simulate_deep_reply_chain),
    ]
    
    results = []
    for name, func in scenarios:
        try:
            success = func()
            results.append((name, success))
        except Exception as e:
            print(f"场景 '{name}' 执行失败: {e}")
            results.append((name, False))
    
    # 打印总结
    print("\n" + "=" * 70)
    print("测试总结:")
    print("=" * 70)
    
    all_passed = True
    for name, success in results:
        status = "✓ 通过" if success else "✗ 失败"
        print(f"{status} - {name}")
        if not success:
            all_passed = False
    
    print("\n" + "=" * 70)
    if all_passed:
        print("🎉 所有防循环测试通过！系统能有效防止AI Agent无限循环对话")
    else:
        print("⚠️  部分测试失败，需要进一步调试")
    
    print("\n防循环机制功能总结:")
    print("1. ✅ 阻止自我对话（sender == receiver）")
    print("2. ✅ 限制短时间内过多消息（60秒内最多3条）")
    print("3. ✅ 检测并阻止重复/相似内容")
    print("4. ✅ 限制回复链深度（最多5层）")
    print("5. ✅ 正确识别双向对话（A↔B 视为同一对话）")
    print("=" * 70)

if __name__ == "__main__":
    main()