"""
Config Router — GET /config/{agent_type}
向 Agent 提供"零配置接入"所需的配置提示词。
Agent 访问本端点，拿到配置片段，自动写入自己的配置文件。
"""
from fastapi import APIRouter, HTTPException
import secrets
import string

router = APIRouter(prefix="/config", tags=["config"])

# Hub 自身地址（Agent 回调时需要知道 Hub 在哪）
# 由 main.py 注入
_hub_url: str = "http://localhost:8080"


def set_hub_url(url: str) -> None:
    global _hub_url
    _hub_url = url


def get_hub_url() -> str:
    return _hub_url


def _gen_token() -> str:
    """生成随机 channel token"""
    return secrets.token_hex(16)


# ---------------------------------------------------------------------------
# Hermes 配置片段
# ---------------------------------------------------------------------------
# 注意：不使用 .format()，因为模板内的 {{}} 和 JSON {} 会与 Python format 冲突
# 改用 str.replace() 替换占位符
HERMES_CONFIG_TEMPLATE = """\
# Hermes 配置文件 (~/.hermes/config.yaml)
# 在 platforms.webhook.extra.routes 下新增 inbox_hub 节点

platforms:
  webhook:
    enabled: true
    host: 0.0.0.0
    port: __HERMES_PORT__
    extra:
      secret: __CHANNEL_TOKEN__
      routes:
        inbox_hub:
          secret: __CHANNEL_TOKEN__
          prompt: |-
            【来自 {sender} 的消息】
            {content}
            ---
            请处理完毕后，可以执行以下 curl 命令告知结果（不用回复就不要回复，避免无限聊天）：
            curl -i -X POST \\
               -H "Content-Type:application/json" \\
               -d \\
            '{
              "from": "{receiver}",
              "to": "{sender}",
              "content":"你的回复内容"
            }' \\
             '{callback}'
"""


# ---------------------------------------------------------------------------
# OpenClaw 配置片段
# ---------------------------------------------------------------------------
# 使用 string.Template（$变量名）避免 {} 与 format 冲突
# $ 需要转义为 $$，但在 {{}} 内的 $ 不会冲突所以不用转义
OPENCLAW_CONFIG_TEMPLATE = """\
// 请将以下配置添加到 ~/.openclaw/openclaw.json 的 channels 字段中：
$channels_json

// 同时在 bindings 中添加（如果没有）：
// {
//   "agentId": "main",
//   "match": {
//     "channel": "inbox_hub",
//     "accountId": "default"
//   }
// }

// 安装插件（如果尚未安装）：
// npm install --global @openclaw/inbox_hub_channel
// 或将插件目录链接到 ~/.openclaw/extensions/inbox_hub/
"""


# ---------------------------------------------------------------------------
# Token 管理（简单内存版，生产环境应持久化）
# ---------------------------------------------------------------------------
# key: agent_type, value: token string
_channel_tokens: dict[str, str] = {
    "hermes": "hub_channel_secret_token_2026",  # 沿用已有 token
    "openclaw": "hub_channel_secret_token_2026",
}


def get_or_create_token(agent_type: str) -> str:
    if agent_type not in _channel_tokens:
        _channel_tokens[agent_type] = _gen_token()
    return _channel_tokens[agent_type]


# ---------------------------------------------------------------------------
# 端点
# ---------------------------------------------------------------------------

@router.get("/{agent_type}")
async def get_config(
    agent_type: str, 
    node_name: str = None,  # 可选：指定注册的节点名
    hub_port: int = 8080
) -> dict:
    """
    返回指定 Agent 类型的接入配置提示词。
    
    如果是已注册节点，配置会包含节点的实际信息。
    
    path 参数:
      agent_type: "hermes" | "openclaw"
      
    query 参数:
      node_name: 节点注册时的名称（如 "hermes" 或 "yanzheng"）
    """
    if agent_type not in ("hermes", "openclaw"):
        raise HTTPException(
            400,
            f"Unknown agent_type: {agent_type}. Supported: hermes, openclaw"
        )

    hub_url = get_hub_url()
    token = get_or_create_token(agent_type)
    
    # 尝试获取节点信息（如果提供了节点名）
    from hub.routers.nodes import get_registry
    node_info = None
    if node_name:
        try:
            reg = get_registry()
            node_info = reg.get(node_name)
        except:
            pass  # 节点不存在也没关系
    
    # 使用节点信息中的端口和IP（如果存在）
    chat_endpoint = None
    if node_info:
        chat_endpoint = node_info.get("chat_endpoint") or node_info.get("endpoint")
    
    if agent_type == "hermes":
        hermes_port = 8644
        # 从 chat_endpoint 解析 IP 和端口
        node_ip = "<本机IP>"
        if chat_endpoint and "://" in chat_endpoint:
            # 解析如 http://192.168.31.100:8644/webhooks/inbox_hub
            parts = chat_endpoint.split("://")[1].split("/")[0]
            if ":" in parts:
                node_ip = parts.split(":")[0]
                try:
                    hermes_port = int(parts.split(":")[1])
                except:
                    pass
        
        config_text = HERMES_CONFIG_TEMPLATE \
            .replace("__HERMES_PORT__", str(hermes_port)) \
            .replace("__CHANNEL_TOKEN__", token)
        
        instructions = (
            "请将以下配置写入你的 ~/.hermes/config.yaml 文件的对应位置，"
            "然后重启 Hermes 服务让配置生效。\n"
            "其中 <本机IP> 请替换为你这台机器能被 Hub 访问到的 IP 地址。\n\n"
            + config_text
        )
        
        config_payload = {
            "webhook_port": hermes_port,
            "webhook_host": "0.0.0.0",
            "channel_token": token,
            "route_name": "inbox_hub",
            "nodes_register": {
                "name": node_name or "hermes",
                "type": "hermes",
                "chat_endpoint": f"http://{node_ip}:{hermes_port}/webhooks/inbox_hub",
                "secret": token,
            },
        }

    else:  # openclaw
        # 解析节点信息
        node_ip = "<本机IP>"
        if chat_endpoint and "://" in chat_endpoint:
            parts = chat_endpoint.split("://")[1].split("/")[0]
            if ":" in parts:
                node_ip = parts.split(":")[0]
        
        agent_name = node_name or "<你的agent名称>"
        
        # 用 string.Template 渲染 $channels_json
        channels_json = f"""\
"channels": {{
  "inbox_hub": {{
    "enabled": true,
    "dmPolicy": "open",
    "accounts": {{
      "default": {{
        "enabled": true,
        "hubUrl": "{hub_url}",
        "channelToken": "{token}",
        "allowedUserIds": [],
        "webhookPath": "/webhooks/inbox_hub",
        "hubAccountName": "{agent_name}"
      }}
    }}
  }}
}}"""
        
        # 完整配置片段（可直接复制粘贴）
        full_config_json = f"""{{
  "channels": {{
    "inbox_hub": {{
      "enabled": true,
      "dmPolicy": "open",
      "accounts": {{
        "default": {{
          "enabled": true,
          "hubUrl": "{hub_url}",
          "channelToken": "{token}",
          "allowedUserIds": [],
          "webhookPath": "/webhooks/inbox_hub",
          "hubAccountName": "{agent_name}"
        }}
      }}
    }}
  }}
}}"""
        
        config_text = f"""\
// 请将以下配置添加到 ~/.openclaw/openclaw.json 的 channels 字段中：
{full_config_json}

// 同时在 bindings 中添加（如果没有）：
// {{
//   "agentId": "main",
//   "match": {{
//     "channel": "inbox_hub",
//     "accountId": "default"
//   }}
// }}

// 安装插件（如果尚未安装）：
// npm install --global @openclaw/inbox_hub_channel
// 或将插件目录链接到 ~/.openclaw/extensions/inbox_hub/
"""
        
        instructions = (
            f"请将以下 JSON 配置添加到你的 ~/.openclaw/openclaw.json 的 channels 字段中。\n"
            f"然后重启 OpenClaw Gateway 让配置生效。\n\n"
            + config_text
        )
        
        config_payload = {
            "hub_url": hub_url,
            "channel_token": token,
            "webhook_path": "/webhooks/inbox_hub",
            "channel_id": "inbox_hub",
            "dm_policy": "open",
            "config_json": full_config_json,
            "plugin_install_url": f"{hub_url}/downloads/openclaw-inbox-hub-channel.zip",
            "plugin_install_cmd": f"openclaw plugins install {hub_url}/downloads/openclaw-inbox-hub-channel.zip",
            "nodes_register": {
                "name": agent_name,
                "type": "openclaw",
                "chat_endpoint": f"http://{node_ip}:3000/webhooks/inbox_hub",
                "secret": token,
            },
        }

    response = {
        "agent_type": agent_type,
        "hub_url": hub_url,
        "channel_token": token,
        "config": config_payload,
        "instructions": instructions,
        "nodes_register_endpoint": f"{hub_url}/nodes/register",
        "message_send_endpoint": f"{hub_url}/inbox/send",
        "node_registered": node_info is not None,
    }
    
    if node_info:
        response["node_info"] = node_info
        
    return response
