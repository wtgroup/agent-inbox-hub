"""Hub 配置模型"""
from pydantic import BaseModel
from typing import List, Optional


class HubConfig(BaseModel):
    host: str = "0.0.0.0"
    port: int = 8080
    secret: str = "hub_shared_secret_key"


class DeliveryConfig(BaseModel):
    retry_max: int = 3
    retry_delay_seconds: List[int] = [5, 15, 60]
    timeout_seconds: int = 30


class MessageConfig(BaseModel):
    max_size_kb: int = 1024
    expire_seconds: int = 300
    allowed_types: List[str] = ["message", "task", "response"]


class Config(BaseModel):
    inbox_root: str = "/mnt/fnnas/Team/Public/inbox"
    hub: HubConfig = HubConfig()
    delivery: DeliveryConfig = DeliveryConfig()
    message: MessageConfig = MessageConfig()
    allowed_pairs: Optional[List[List[str]]] = None
