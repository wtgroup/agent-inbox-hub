#!/usr/bin/env python3
"""
完整测试流程：
1. 启动 Hub（后台）
2. 启动两个模拟 Agent callback server
3. 注册节点
4. hermes 发送消息给 openclaw
5. 验证 openclaw 收到
6. openclaw 通过 /callback 回复
7. 验证 hermes 收到回复
8. 清理
"""
import sys
sys.path.insert(0, '/mnt/fnnas/Team/Public/inbox')

import subprocess
import time
import httpx
import asyncio
import signal
import os

HUB_URL = "http://localhost:8080"
HUB_PORT = 8080
CB_HERMES = 9001
CB_OPENCLAW = 9002
processes = []


def run(cmd, background=False, log_file=None):
    kw = {}
    if background:
        kw["stdout"] = open(log_file or "/tmp/test_bg.log", "w")
        kw["stderr"] = subprocess.STDOUT
        kw["start_new_session"] = True
    p = subprocess.Popen(cmd, **kw)
    if background:
        processes.append(p)
    return p


def stop_all():
    for p in processes:
        try:
            os.killpg(os.getpgid(p.pid), signal.SIGTERM)
        except:
            pass
    # 也杀一下可能的残留
    for port in [HUB_PORT, CB_HERMES, CB_OPENCLAW]:
        subprocess.run(f"fuser -k {port}/tcp 2>/dev/null", shell=True)


def wait_port(port, timeout=10):
    start = time.time()
    while time.time() - start < timeout:
        try:
            httpx.get(f"http://localhost:{port}/health", timeout=2)
            return True
        except:
            time.sleep(0.5)
    return False


async def test():
    print("=== 启动 Hub ===")
    run(["/usr/bin/python3.12", "-m", "hub.main"], background=True, log_file="/tmp/hub_test.log")
    if not wait_port(HUB_PORT):
        print("❌ Hub 启动失败")
        return

    # 注册节点
    for name, port in [("hermes", CB_HERMES), ("openclaw", CB_OPENCLAW)]:
        r = httpx.post(f"{HUB_URL}/nodes/register", json={
            "name": name, "type": name, "endpoint": f"http://localhost:{port}"
        }, timeout=10)
        print(f"  注册 {name}: {r.json()}")

    # 发送消息
    print("\n=== hermes 发送消息给 openclaw ===")
    r = httpx.post(f"{HUB_URL}/inbox/send", json={
        "from_node": "hermes",
        "to_node": "openclaw",
        "type": "message",
        "content": "你好，请告诉我当前任务进度",
        "expect_reply": True,
    }, timeout=10)
    print(f"  发送结果: {r.json()}")
    msg_id = r.json()["id"]

    # 等待投递
    print("\n=== 等待投递（5秒）===")
    await asyncio.sleep(5)

    # 检查 openclaw inbox
    r = httpx.get(f"{HUB_URL}/inbox/openclaw", timeout=10)
    inbox = r.json()["inbox"]
    found = [m for m in inbox if m["id"] == msg_id]
    if found:
        print(f"  ✅ openclaw 收件箱有消息: status={found[0]['status']}")
    else:
        print(f"  ❌ openclaw 收件箱没有找到消息")

    # openclaw 通过 /callback 回复
    print("\n=== openclaw 通过 /callback 回复 hermes ===")
    r = httpx.post(f"{HUB_URL}/callback", json={
        "from_node": "openclaw",
        "to_node": "hermes",
        "reply_to": msg_id,
        "content": "当前任务：模块A已完成，模块B开发中",
        "type": "response",
    }, timeout=10)
    print(f"  回复结果: {r.json()}")

    await asyncio.sleep(3)

    # 检查 hermes inbox
    r = httpx.get(f"{HUB_URL}/inbox/hermes", timeout=10)
    inbox = r.json()["inbox"]
    replies = [m for m in inbox if m.get("reply_to") == msg_id]
    if replies:
        print(f"  ✅ hermes 收到回复: {replies[0]['content']}")
    else:
        print(f"  ❌ hermes 未收到回复")

    # 检查 hermes sent 状态
    r = httpx.get(f"{HUB_URL}/inbox/hermes/sent", timeout=10)
    sent = r.json()["sent"]
    replied = [m for m in sent if m["id"] == msg_id and m["status"] == "replied"]
    if replied:
        print(f"  ✅ hermes sent 消息已标记 replied")
    else:
        print(f"  ❌ hermes sent 消息状态不是 replied")

    print("\n=== 测试完成 ===")


async def main():
    try:
        await test()
    finally:
        stop_all()


if __name__ == "__main__":
    asyncio.run(main())
