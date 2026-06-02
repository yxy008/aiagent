"""工具处理器：处理 tools/list 和 tools/call。

本文件实现了 MCP 服务器端工具相关的 JSON-RPC 方法处理：

- tools/list: 返回服务器上所有注册的工具列表
  支持可选的 name 过滤参数（非标准扩展），按名称筛选单个工具
  
- tools/call: 调用指定的工具并返回执行结果
  参数：name（工具名称）、arguments（工具参数）
  结果：ToolResult 序列化后的字典

在 MCP 协议栈中的角色：
  本 Handler 是最核心的业务处理器之一，负责将客户端的工具调用请求
  转发到 ServerRegistry 中注册的具体工具实现。

数据流：
  tools/list → ToolHandler._handle_list() → registry.list_tools()
  tools/call → ToolHandler._handle_call() → registry.call_tool()
"""

from typing import Any

from src.mcp.protocol.errors import (
    JSONRPCError,
    INVALID_PARAMS,
    METHOD_NOT_FOUND,
    tool_not_found_error,
)
from src.mcp.server.registry import ServerRegistry


class ToolHandler:
    """处理 tools/list 和 tools/call JSON-RPC 方法的请求。

    依赖于 ServerRegistry 中的工具注册表来获取工具定义和执行工具调用。
    """

    def __init__(self, registry: ServerRegistry):
        """初始化工具处理器。

        Args:
            registry: 服务器注册表，包含所有已注册的工具
        """
        self.registry = registry

    def can_handle(self, method: str) -> bool:
        """判断是否可以处理该 JSON-RPC 方法。

        工具处理器只处理 tools/list 和 tools/call。

        Args:
            method: JSON-RPC 方法名

        Returns:
            True 表示可以处理
        """
        return method in ("tools/list", "tools/call")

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
        if method == "tools/list":
            return self._handle_list(params)
        elif method == "tools/call":
            return await self._handle_call(params)
        else:
            # 理论上 can_handle 已过滤，但保留防御性代码
            raise METHOD_NOT_FOUND

    def _handle_list(self, params: dict[str, Any]) -> dict[str, Any]:
        """处理 tools/list 请求：返回所有注册的工具定义列表。

        支持可选的 name 过滤参数（非标准 MCP 扩展）：
        - 如果指定了 name，只返回匹配的工具（或空列表）
        - 否则返回所有工具

        Args:
            params: 请求参数字典，可选 "name" 过滤

        Returns:
            {"tools": [...]} 格式的工具定义列表
        """
        # 可选的名称过滤（非标准 MCP 扩展）
        name_filter = params.get("name")
        if name_filter:  # 指定了工具名称，只返回该工具
            tool = self.registry.get_tool(name_filter)
            if tool:  # 找到匹配工具
                return {"tools": [tool.to_dict()]}
            return {"tools": []}  # 未找到，返回空列表

        # 未指定过滤，返回所有已注册工具
        return {"tools": self.registry.list_tools()}

    async def _handle_call(self, params: dict[str, Any]) -> dict[str, Any]:
        """处理 tools/call 请求：调用指定的工具并返回结果。

        流程：
          1. 从参数中提取工具名称和参数
          2. 验证工具名称不能为空
          3. 验证工具是否已注册
          4. 调用 registry.call_tool() 执行工具
          5. 返回执行结果

        Args:
            params: 包含 "name"（工具名）和 "arguments"（工具参数）的字典

        Returns:
            ToolResult.to_dict() 序列化后的结果

        Raises:
            JSONRPCError: 缺少 name 参数或工具不存在
        """
        name = params.get("name")  # 工具名称
        arguments = params.get("arguments", {})  # 工具参数，默认空字典

        # 验证工具名称必须提供
        if not name:
            raise JSONRPCError(INVALID_PARAMS.code, "Missing required parameter: name")

        # 验证工具是否已注册
        if not self.registry.has_tool(name):
            raise tool_not_found_error(name)

        # 执行工具调用并返回结果
        result = await self.registry.call_tool(name, arguments)
        return result.to_dict()