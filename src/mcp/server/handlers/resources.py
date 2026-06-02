"""资源处理器：处理 resources/list 和 resources/read。

本文件实现了 MCP 服务器端资源相关的 JSON-RPC 方法处理：

- resources/list: 返回服务器上所有注册的资源列表
  返回所有已注册资源的元数据（URI、名称、描述、MIME 类型）

- resources/read: 读取指定 URI 的资源内容
  参数：uri（资源唯一标识符）
  结果：资源的文本内容及其 MIME 类型

在 MCP 协议栈中的角色：
  资源处理器让客户端可以发现和读取服务器端的数据源。
  适用于暴露配置文件、文档、状态信息等只读数据。

数据流：
  resources/list → ResourceHandler._handle_list() → registry.list_resources()
  resources/read → ResourceHandler._handle_read() → registry.read_resource()
"""

from typing import Any

from src.mcp.protocol.errors import (
    JSONRPCError,
    INVALID_PARAMS,
    METHOD_NOT_FOUND,
)
from src.mcp.server.registry import ServerRegistry


class ResourceHandler:
    """处理 resources/list 和 resources/read JSON-RPC 方法的请求。

    依赖于 ServerRegistry 中的资源注册表来获取资源定义和读取资源内容。
    """

    def __init__(self, registry: ServerRegistry):
        """初始化资源处理器。

        Args:
            registry: 服务器注册表，包含所有已注册的资源
        """
        self.registry = registry

    def can_handle(self, method: str) -> bool:
        """判断是否可以处理该 JSON-RPC 方法。

        资源处理器只处理 resources/list 和 resources/read。

        Args:
            method: JSON-RPC 方法名

        Returns:
            True 表示可以处理
        """
        return method in ("resources/list", "resources/read")

    async def handle(self, method: str, params: dict[str, Any]) -> Any:
        """将方法调用路由到具体的处理函数。

        Args:
            method: JSON-RPC 方法名
            params: 方法参数

        Returns:
            处理结果

        Raises:
            METHOD_NOT_FOUND: 方法不在处理范围内
        """
        if method == "resources/list":
            return self._handle_list(params)
        elif method == "resources/read":
            return self._handle_read(params)
        else:
            # 理论上 can_handle 已过滤，保留防御性代码
            raise METHOD_NOT_FOUND

    def _handle_list(self, params: dict[str, Any]) -> dict[str, Any]:
        """处理 resources/list 请求：返回所有注册的资源列表。

        Args:
            params: 请求参数（resources/list 通常无参数）

        Returns:
            {"resources": [...]} 格式的资源定义列表
        """
        return {"resources": self.registry.list_resources()}

    async def _handle_read(self, params: dict[str, Any]) -> dict[str, Any]:
        """处理 resources/read 请求：读取指定 URI 的资源内容。

        流程：
          1. 从参数中提取 URI
          2. 验证 URI 不能为空
          3. 从注册表查找并读取资源
          4. 如果不存在则返回错误
          5. 返回资源内容和元数据

        Args:
            params: 包含 "uri" 键的参数字典

        Returns:
            {"contents": [...]} 格式的资源内容列表

        Raises:
            JSONRPCError: URI 缺失或资源不存在
        """
        uri = params.get("uri")
        # 验证 URI 参数必须提供
        if not uri:
            raise JSONRPCError(INVALID_PARAMS.code, "Missing required parameter: uri")

        # 从注册表读取资源内容
        text = self.registry.read_resource(uri)
        if text is None:  # 资源不存在
            raise JSONRPCError(
                INVALID_PARAMS.code,
                f"Resource not found: {uri}",
                {"uri": uri},  # data 中包含 URI 便于调试
            )

        # 返回符合 MCP 协议的资源内容格式
        return {
            "contents": [
                {"uri": uri, "mimeType": "text/plain", "text": text}
            ]
        }