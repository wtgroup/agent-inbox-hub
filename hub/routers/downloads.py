"""
插件包下载路由 — GET /downloads/openclaw-inbox-hub-channel.zip
提供 OpenClaw Channel 插件的打包下载。
"""
import os
import zipfile
import tempfile
import shutil
from pathlib import Path
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

router = APIRouter(prefix="/downloads", tags=["downloads"])

# OpenClaw 插件目录路径
PLUGIN_SOURCE_DIR = Path(__file__).parent.parent.parent / "openclaw-inbox-hub-channel"

def _create_plugin_zip() -> str:
    """
    创建插件包的 zip 文件
    返回临时文件的路径
    """
    if not PLUGIN_SOURCE_DIR.exists():
        raise HTTPException(
            500, 
            f"Plugin source directory not found: {PLUGIN_SOURCE_DIR}"
        )
    
    # 检查关键文件
    required_files = ["package.json", "index.js", "api.js"]
    for f in required_files:
        if not (PLUGIN_SOURCE_DIR / f).exists():
            raise HTTPException(
                500,
                f"Missing required plugin file: {f}"
            )
    
    # 创建临时文件
    tmp_dir = tempfile.mkdtemp(prefix="hub-plugin-")
    zip_path = os.path.join(tmp_dir, "openclaw-inbox-hub-channel.zip")
    
    try:
        # 创建 zip 文件
        with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
            # 遍历插件目录中的所有文件
            for root, dirs, files in os.walk(PLUGIN_SOURCE_DIR):
                # 排除某些目录
                dirs[:] = [d for d in dirs if d not in ['.git', '__pycache__', 'node_modules', '.vscode']]
                
                for file in files:
                    file_path = os.path.join(root, file)
                    # 排除某些文件类型
                    if file.endswith(('.pyc', '.log', '.tmp', '.swp')):
                        continue
                    
                    # 计算归档路径
                    arcname = os.path.relpath(file_path, PLUGIN_SOURCE_DIR)
                    zipf.write(file_path, arcname)
        
        return zip_path
        
    except Exception as e:
        # 清理临时文件
        if os.path.exists(tmp_dir):
            shutil.rmtree(tmp_dir, ignore_errors=True)
        raise HTTPException(500, f"Failed to create plugin zip: {str(e)}")


@router.get("/openclaw-inbox-hub-channel.zip")
async def download_openclaw_plugin():
    """
    下载 OpenClaw Inbox Hub Channel 插件包
    
    返回一个可以直接用 `openclaw plugins install <url>` 安装的 zip 文件。
    """
    try:
        zip_path = _create_plugin_zip()
        
        # 返回文件响应
        return FileResponse(
            path=zip_path,
            filename="openclaw-inbox-hub-channel.zip",
            media_type="application/zip",
            headers={
                "Content-Disposition": "attachment; filename=openclaw-inbox-hub-channel.zip",
                "Cache-Control": "no-cache",
            }
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, f"Failed to serve plugin download: {str(e)}")


@router.get("/openclaw-inbox-hub-channel/package.json")
async def get_package_json():
    """
    获取插件的 package.json 内容
    """
    package_path = PLUGIN_SOURCE_DIR / "package.json"
    if not package_path.exists():
        raise HTTPException(404, "package.json not found")
    
    with open(package_path, 'r', encoding='utf-8') as f:
        content = f.read()
    
    from fastapi.responses import Response
    return Response(
        content=content,
        media_type="application/json",
        headers={"Cache-Control": "no-cache"}
    )


@router.get("/plugin-install-cmd")
async def get_plugin_install_command():
    """
    返回插件安装命令
    
    返回示例:
    {
        "command": "openclaw plugins install http://192.168.31.189:8080/downloads/openclaw-inbox-hub-channel.zip",
        "description": "在 OpenClaw Agent 上执行此命令安装插件"
    }
    """
    from fastapi import Request
    from urllib.parse import urljoin
    
    # 获取请求的完整 URL 作为基础
    base_url = str(Request.base_url).rstrip('/')
    zip_url = urljoin(base_url, "/downloads/openclaw-inbox-hub-channel.zip")
    
    return {
        "command": f"openclaw plugins install {zip_url}",
        "description": "在 OpenClaw Agent 上执行此命令安装插件",
        "zip_url": zip_url,
        "note": "需要 OpenClaw >= 2026.4.10 版本"
    }


@router.get("/")
async def list_downloads(request: Request):
    """
    列出可用的下载资源
    """
    from urllib.parse import urljoin
    
    base_url = str(request.base_url).rstrip('/')
    
    return {
        "available_downloads": [
            {
                "name": "OpenClaw Inbox Hub Channel Plugin",
                "url": urljoin(base_url, "/downloads/openclaw-inbox-hub-channel.zip"),
                "description": "OpenClaw 插件，用于连接 Inbox Hub",
                "install_command": f"openclaw plugins install {urljoin(base_url, '/downloads/openclaw-inbox-hub-channel.zip')}",
                "documentation": "安装后需要在 openclaw.json 中配置 channels.inbox_hub 段"
            }
        ]
    }