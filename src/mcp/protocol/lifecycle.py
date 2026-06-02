"""MCP 协议生命周期 — 初始化握手和能力协商。

本文件定义了 MCP 协议的握手机制，是整个连接建立的第一个阶段。

MCP 握手流程（Client ↔ Server）：
  Client                                    Server
    │                                          │
    │──── initialize ────────────────────────>│
    │     {protocolVersion, capabilities,     │
    │      clientInfo}                        │
    │                                          │
    │<─── initialize response ───────────────│
    │     {protocolVersion, capabilities,     │
    │      serverInfo}                        │
    │                                          │
    │──── initialized (notification) ────────>│
    │     (client ready)                      │
    │                                          │
    │          === ready state ===             │

关键类：
- InitializeRequest: 客户端发给服务器的初始化请求
- InitializeResult: 服务器的初始化响应
- validate_protocol_version(): 协议版本兼容性检查

协议版本使用日期格式标识（"2024-11-05"），
当前要求客户端和服务器协议版本精确匹配。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from src.mcp.types import Capabilities, Implementation

# 当前支持的 MCP 协议版本（日期格式）
# 客户端和服务器必须使用相同版本才能通信
MCP_PROTOCOL_VERSION = "2024-11-05"


@dataclass
class InitializeRequest:
    """客户端→服务器的初始握手请求。

    包含三部分信息：
    - protocol_version: 客户端使用的 MCP 协议版本
    - capabilities: 客户端声明支持的能力（如 tools、resources、prompts）
    - client_info: 客户端实现元数据（名称和版本）
    """

    protocol_version: str = MCP_PROTOCOL_VERSION  # 客户端协议版本
    capabilities: Capabilities = field(default_factory=Capabilities)  # 客户端能力声明
    client_info: Implementation = field(default_factory=lambda: Implementation("aiagent-client"))  # 客户端元数据

    def to_dict(self) -> dict[str, Any]:
        """序列化为 MCP 握手请求字典（使用 camelCase 键名）。

        Returns:
            包含 protocolVersion、capabilities、clientInfo 的字典
        """
        return {
            "protocolVersion": self.protocol_version,
            "capabilities": self.capabilities.to_dict(),
            "clientInfo": self.client_info.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "InitializeRequest":
        """从 MCP 握手请求字典反序列化。

        Args:
            data: 包含协议版本、能力和客户端信息的字典

        Returns:
            InitializeRequest 实例
        """
        return cls(
            protocol_version=data.get("protocolVersion", MCP_PROTOCOL_VERSION),
            capabilities=Capabilities.from_dict(data.get("capabilities")),
            client_info=Implementation.from_dict(data.get("clientInfo", {})),
        )


@dataclass
class InitializeResult:
    """服务器的初始化响应。

    返回给客户端的信息：
    - protocol_version: 服务器确认的协议版本
    - capabilities: 服务器声明支持的能力
    - server_info: 服务器实现元数据
    - instructions: 可选的使用说明（如 "使用 tools/list 来发现可用工具"）
    """

    protocol_version: str = MCP_PROTOCOL_VERSION  # 服务器协议版本
    capabilities: Capabilities = field(default_factory=Capabilities)  # 服务器能力声明
    server_info: Implementation = field(default_factory=lambda: Implementation("aiagent-server"))  # 服务器元数据
    instructions: str = ""  # 可选的使用说明文字

    def to_dict(self) -> dict[str, Any]:
        """序列化为 MCP 握手响应字典。

        instructions 字段只有非空时才包含。

        Returns:
            包含协议版本、能力、服务器信息的字典
        """
        d: dict[str, Any] = {
            "protocolVersion": self.protocol_version,
            "capabilities": self.capabilities.to_dict(),
            "serverInfo": self.server_info.to_dict(),
        }
        if self.instructions:  # 仅当有使用说明时才序列化
            d["instructions"] = self.instructions
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "InitializeResult":
        """从服务器响应字典反序列化。

        Args:
            data: 服务器的初始化响应字典

        Returns:
            InitializeResult 实例
        """
        return cls(
            protocol_version=data.get("protocolVersion", MCP_PROTOCOL_VERSION),
            capabilities=Capabilities.from_dict(data.get("capabilities")),
            server_info=Implementation.from_dict(data.get("serverInfo", {})),
            instructions=data.get("instructions", ""),
        )


def validate_protocol_version(client_version: str) -> bool:
    """检查客户端和服务器的协议版本是否兼容。

    当前策略：要求精确匹配。未来版本可能支持版本协商（如语义化版本范围）。

    Args:
        client_version: 客户端声明的协议版本

    Returns:
        True 表示版本兼容，False 表示不兼容
    """
    return client_version == MCP_PROTOCOL_VERSION