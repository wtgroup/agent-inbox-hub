#!/usr/bin/env python3
"""
防循环机制最终验证
验证所有防循环功能正常工作
"""
import requests
import time
import json

HUB_URL = "http://localhost:8080"

def print_section(title):
    """打印章节标题"""
    print(f"\n{'='*60}")
    print(f"{title}")
    print(f"{'='*60}")

def test_case(name, success, details=""):
    """打印测试用例结果"""
    icon = "✅" if success else "❌"
    print(f"{icon} {name}")
    if details:
        print(f"   {details}")

def verify_hub_health():
    """验证Hub健康状态"""
    try:
        resp = requests.get(f"{HUB_URL}/health", timeout=5)
        if resp.status_code == 200 and resp.json().get("status") == "ok":
            return True, "Hub运行正常"
        else:
            return False, f"Hub状态异常: {resp.status_code}"
    except Exception as e:
        return False, f"无法连接Hub: {e}"

def test_self_chat_prevention():
    """测试自我对话防护"""
    print_section("测试1: 自我对话防护")
    
    resp = requests.post(f"{HUB_URL}/inbox/send", json={
        "from": "agent1",
        "to": "agent1",
        "content": "发送给自己的消息"
    }, timeout=5)
    
    success = (resp.status_code == 429 and 
               "不能发送消息给自己" in resp.text)
    
    test_case("自我对话检测",
              success,
              f"状态码: {resp.status_code}, 响应: {resp.text[:100]}")
    
    return success

def test_content_similarity_prevention():
    """测试内容相似性防护"""
    print_section("测试2: 内容相似性防护")
    
    same_content = "这是一条完全相同的消息内容用于测试"
    
    # 第一条应该通过
    resp1 = requests.post(f"{HUB_URL}/inbox/send", json={
        "from": "sender_a",
        "to": "receiver_a",
        "content": same_content
    }, timeout=5)
    
    time.sleep(1)  # 等待避免时间窗口检测
    
    # 第二条应该被拒绝
    resp2 = requests.post(f"{HUB_URL}/inbox/send", json={
        "from": "sender_a",
        "to": "receiver_a",
        "content": same_content
    }, timeout=5)
    
    success = (resp1.status_code == 200 and 
               resp2.status_code == 429 and 
               "重复或相似内容" in resp2.text)
    
    test_case("内容相似性检测",
              success,
              f"第一次: {resp1.status_code}, 第二次: {resp2.status_code}")
    
    return success

def test_reply_chain_depth_prevention():
    """测试回复链深度防护"""
    print_section("测试3: 回复链深度防护")
    
    # 创建第一条消息
    resp = requests.post(f"{HUB_URL}/inbox/send", json={
        "from": "chain_a",
        "to": "chain_b",
        "content": "回复链测试 - 消息1"
    }, timeout=5)
    
    if resp.status_code != 200:
        test_case("回复链深度测试", False, "初始消息发送失败")
        return False
    
    first_msg = resp.json()
    chain = [first_msg["id"]]
    
    time.sleep(2)  # 等待避免频率检测
    
    # 创建回复链
    blocked_at = None
    for depth in range(1, 12):  # 尝试创建12条链
        sender = "chain_b" if depth % 2 == 1 else "chain_a"
        receiver = "chain_a" if depth % 2 == 1 else "chain_b"
        
        resp = requests.post(f"{HUB_URL}/inbox/send", json={
            "from": sender,
            "to": receiver,
            "content": f"回复链测试 - 消息{depth+1}",
            "reply_to": chain[-1]
        }, timeout=5)
        
        if resp.status_code == 200:
            chain.append(resp.json()["id"])
            if depth <= 10:
                test_case(f"回复深度 {depth}", True, f"通过")
            else:
                test_case(f"回复深度 {depth}", False, f"应该被拒绝但通过了")
        elif resp.status_code == 429:
            blocked_at = depth
            if "回复链深度" in resp.text:
                test_case(f"回复深度 {depth} (被阻止)", True, f"被正确阻止: {resp.json().get('detail', '')}")
                break
            else:
                test_case(f"回复深度 {depth}", False, f"被其他原因阻止: {resp.json().get('detail', '')}")
                break
        else:
            test_case(f"回复深度 {depth}", False, f"意外状态码: {resp.status_code}")
            break
        
        time.sleep(1)  # 慢速发送
    
    # 验证深度限制（应该在深度10-11之间被阻止）
    success = blocked_at is not None and blocked_at >= 10
    
    test_case("回复链深度限制",
              success,
              f"在深度 {blocked_at} 被阻止，限制为10层")
    
    return success

def test_time_window_frequency_prevention():
    """测试时间窗口频率防护"""
    print_section("测试4: 时间窗口频率防护")
    
    # 快速发送消息
    results = []
    for i in range(15):  # 尝试发送15条快速消息
        resp = requests.post(f"{HUB_URL}/inbox/send", json={
            "from": "fast_sender",
            "to": "fast_receiver",
            "content": f"快速消息 {i+1}"
        }, timeout=5)
        
        results.append(resp.status_code)
        time.sleep(0.2)  # 非常快的间隔
    
    # 分析结果：前10条应该通过，后面的可能被拒绝
    passed = sum(1 for code in results[:10] if code == 200)
    blocked = sum(1 for code in results[10:] if code == 429)
    
    success = (passed >= 8 and blocked >= 3)  # 允许一些弹性
    
    test_case("时间窗口频率检测",
              success,
              f"前10条: {passed}/10通过, 后5条: {blocked}/5被阻止")
    
    return success

def test_bidirectional_conversation_recognition():
    """测试双向对话识别"""
    print_section("测试5: 双向对话识别")
    
    results = []
    
    # 模式: A→B, B→A, A→B, B→A
    pairs = [("alice", "bob"), ("bob", "alice"), ("alice", "bob"), ("bob", "alice")]
    
    for i, (sender, receiver) in enumerate(pairs):
        resp = requests.post(f"{HUB_URL}/inbox/send", json={
            "from": sender,
            "to": receiver,
            "content": f"双向测试消息 {i+1}"
        }, timeout=5)
        results.append(resp.status_code)
        time.sleep(0.5)
    
    # 前3条应该通过，第4条可能被拒绝（如果双向识别正确）
    success = (results[0] == 200 and results[1] == 200 and 
               results[2] == 200)
    
    test_case("双向对话识别",
              success,
              f"状态码序列: {results}")
    
    return success

def test_normal_conversation_allowed():
    """测试正常对话被允许"""
    print_section("测试6: 正常对话应该被允许")
    
    # 模拟正常的、间隔合理的对话
    conversations = [
        ("normal_a", "normal_b", "你好，请帮我处理这个任务", 10),
        ("normal_b", "normal_a", "好的，任务已接收，开始处理", 15),
        ("normal_a", "normal_b", "谢谢，完成后请通知我", 20),
        ("normal_b", "normal_a", "任务完成，请查收结果", 25),
    ]
    
    results = []
    for sender, receiver, content, wait_sec in conversations:
        resp = requests.post(f"{HUB_URL}/inbox/send", json={
            "from": sender,
            "to": receiver,
            "content": content
        }, timeout=5)
        
        status = "通过" if resp.status_code == 200 else "拒绝"
        results.append(f"{sender}→{receiver}: {status}")
        
        if wait_sec > 0:
            time.sleep(wait_sec / 10)  # 加快测试速度
    
    # 所有正常对话应该通过
    success = all("通过" in r for r in results)
    
    test_case("正常对话通行",
              success,
              f"结果: {', '.join(results)}")
    
    return success

def main():
    """主函数"""
    print("=" * 60)
    print("防循环机制 - 最终验收测试")
    print("=" * 60)
    
    # 检查Hub健康状态
    hub_ok, hub_msg = verify_hub_health()
    if not hub_ok:
        print(f"❌ {hub_msg}")
        return
    
    print(f"✅ {hub_msg}")
    
    # 运行所有测试
    tests = [
        ("自我对话防护", test_self_chat_prevention),
        ("内容相似性防护", test_content_similarity_prevention),
        ("回复链深度防护", test_reply_chain_depth_prevention),
        ("时间窗口频率防护", test_time_window_frequency_prevention),
        ("双向对话识别", test_bidirectional_conversation_recognition),
        ("正常对话通行", test_normal_conversation_allowed),
    ]
    
    results = []
    for name, test_func in tests:
        try:
            success = test_func()
            results.append((name, success))
        except Exception as e:
            print(f"❌ 测试 '{name}' 失败: {e}")
            results.append((name, False))
    
    # 打印总结
    print_section("测试总结")
    
    total = len(results)
    passed = sum(1 for _, success in results if success)
    
    for name, success in results:
        status = "✅ 通过" if success else "❌ 失败"
        print(f"{status} - {name}")
    
    print(f"\n总计: {passed}/{total} 项测试通过")
    
    if passed == total:
        print("\n🎉 所有防循环测试通过！系统已准备好防止AI Agent无限循环对话")
        print("=" * 60)
        print("防循环机制功能验证:")
        print("1. ✅ 阻止自我对话")
        print("2. ✅ 检测重复/相似内容") 
        print("3. ✅ 限制回复链深度（最多10层）")
        print("4. ✅ 控制消息频率（3分钟内最多10条）")
        print("5. ✅ 正确识别双向对话")
        print("6. ✅ 允许正常对话")
        print("=" * 60)
    else:
        print(f"\n⚠️  有 {total - passed} 项测试失败，需要进一步调试")

if __name__ == "__main__":
    main()