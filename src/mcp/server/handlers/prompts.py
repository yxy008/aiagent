"""提示模板处理器：处理 prompts/list 和 prompts/get。

本文件实现了 MCP 服务器端提示模板相关的 JSON-RPC 方法处理：

- prompts/list: 返回服务器上所有注册的提示模板列表
  返回每个模板的元数据（名称、描述、参数定义）

- prompts/get: 获取指定提示模板的内容
  参数：name（模板名称）、arguments（可选的模板参数）
  结果：消息列表（符合 MCP 协议的 prompt message 格式）

在 MCP 协议栈中的角色：
  提示模板处理器让客户端可以获取预定义的提示词模板，
  用于引导 AI 模型执行特定任务。例如提供标准的系统提示词、
  角色定义、任务模板等。

数据流：
  prompts/list → PromptHandler._handle_list() → registry.list_prompts()
  prompts/get → PromptHandler._handle_get() → registry.get_prompt()
"""

from typing import Any

from src.mcp.protocol.errors import (
    JSONRPCError,
    INVALID_PARAMS,
    METHOD_NOT_FOUND,
)
from src.mcp.server.registry import ServerRegistry


class PromptHandler:
    """处理 prompts/list 和 prompts/get JSON-RPC 方法的请求。

    依赖于 ServerRegistry 中的提示模板注册表来获取模板定义和内容。
    """

    def __init__(self, registry: ServerRegistry):
        """初始化提示模板处理器。

        Args:
            registry: 服务器注册表，包含所有已注册的提示模板
        """
        self.registry = registry

    def can_handle(self, method: str) -> bool:
        """判断是否可以处理该 JSON-RPC 方法。

        提示模板处理器只处理 prompts/list 和 prompts/get。

        Args:
            method: JSON-RPC 方法名

        Returns:
            True 表示可以处理
        """
        return method in ("prompts/list", "prompts/get")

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
        if method == "prompts/list":
            return self._handle_list(params)
        elif method == "prompts/get":
            return self._handle_get(params)
        else:
            # 理论上 can_handle 已过滤，保留防御性代码
            raise METHOD_NOT_FOUND

    def _handle_list(self, params: dict[str, Any]) -> dict[str, Any]:
        """处理 prompts/list 请求：返回所有注册的提示模板列表。

        Args:
            params: 请求参数（prompts/list 通常无参数）

        Returns:
            {"prompts": [...]} 格式的提示模板定义列表
        """
        return {"prompts": self.registry.list_prompts()}

    def _handle_get(self, params: dict[str, Any]) -> dict[str, Any]:
        """处理 prompts/get 请求：获取指定提示模板的内容。

        流程：
          1. 从参数中提取模板名称和可选参数
          2. 验证模板名称不能为空
          3. 从注册表获取模板内容
          4. 如果不存在则返回错误
          5. 返回消息列表

        Args:
            params: 包含 "name"（模板名）和可选 "arguments" 的字典

        Returns:
            {"messages": [...]} 格式的消息列表

        Raises:
            JSONRPCError: 模板名称缺失或模板不存在
        """
        name = params.get("name")  # 提示模板名称
        arguments = params.get("arguments")  # 可选的模板参数

        # 验证模板名称必须提供
        if not name:
            raise JSONRPCError(INVALID_PARAMS.code, "Missing required parameter: name")

        # 从注册表获取模板内容
        messages = self.registry.get_prompt(name, arguments)
        if messages is None:  # 模板不存在
            raise JSONRPCError(
                INVALID_PARAMS.code,
                f"Prompt not found: {name}",
                {"prompt_name": name},  # data 中包含模板名便于调试
            )

        return {"messages": messages}