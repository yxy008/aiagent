"""服务器端工具/资源/提示模板注册中心。

本文件是 MCP 服务器端的注册表，管理所有对外暴露的能力：
- 工具（Tools）：可被客户端调用的远程函数
- 资源（Resources）：可被客户端读取的数据源
- 提示模板（Prompts）：可被客户端获取的提示模板

设计理念：
- 注册表与 Handler 分离：注册表负责存储和管理，Handler 负责处理 JSON-RPC 请求
- 线程安全：使用字典存储，asyncio 单线程模型下天然安全
- 传输无关：不依赖任何具体的传输层实现

工具注册在注册表中的数据流：
  tools/list → list_tools() → 返回工具列表
  tools/call → call_tool() → 调用 handler 并返回结果

Handler 可以同步或异步（通过 inspect.isawaitable 自动检测）。
工具调用结果支持多种返回格式：
  - ToolResult 直接返回
  - dict 自动序列化为 JSON 文本
  - 其他类型转为字符串文本
"""

from __future__ import annotations

import json
from typing import Any, Callable

from src.mcp.types import MCPTool, Resource, Prompt, ToolResult


# 工具处理器类型别名：可以是同步或异步的可调用对象
ToolHandler = Callable[..., Any]


class ToolEntry:
    """注册中心中的工具条目 — 包含工具定义和对应的处理器函数。

    每个 ToolEntry 将工具的元数据（名称、描述、参数）与执行逻辑绑定。
    """

    def __init__(self, tool: MCPTool, handler: ToolHandler):
        """初始化工具条目。

        Args:
            tool: 工具定义（名称、描述、输入参数 schema）
            handler: 工具处理器函数，接收 **kwargs 参数
        """
        self.tool = tool
        self.handler = handler

    def to_dict(self) -> dict[str, Any]:
        """序列化为 MCP 协议格式的字典（供 tools/list 使用）。

        Returns:
            工具定义字典
        """
        return self.tool.to_dict()


class ResourceEntry:
    """注册中心中的资源条目 — 包含资源定义和读取处理器。

    每个 ResourceEntry 将资源的元数据（URI、名称、描述）与读取逻辑绑定。
    """

    def __init__(self, resource: Resource, read_handler: Callable[[], str]):
        """初始化资源条目。

        Args:
            resource: 资源定义
            read_handler: 读取处理器，返回资源文本内容
        """
        self.resource = resource
        self.read_handler = read_handler

    def to_dict(self) -> dict[str, Any]:
        """序列化为 MCP 协议格式的字典（供 resources/list 使用）。

        Returns:
            资源定义字典
        """
        return self.resource.to_dict()


class PromptEntry:
    """注册中心中的提示模板条目 — 包含提示定义和获取处理器。

    每个 PromptEntry 将提示模板的元数据（名称、描述、参数）与获取逻辑绑定。
    """

    def __init__(self, prompt: Prompt, get_handler: Callable[[dict[str, Any] | None], list[dict[str, Any]]]):
        """初始化提示模板条目。

        Args:
            prompt: 提示模板定义
            get_handler: 获取处理器，接收可选参数返回消息列表
        """
        self.prompt = prompt
        self.get_handler = get_handler

    def to_dict(self) -> dict[str, Any]:
        """序列化为 MCP 协议格式的字典（供 prompts/list 使用）。

        Returns:
            提示模板定义字典
        """
        return self.prompt.to_dict()


class ServerRegistry:
    """服务器注册中心 — 管理所有暴露的 tools、resources 和 prompts。

    提供三类操作：
    - 注册：register_tool / register_resource / register_prompt
    - 列表：list_tools / list_resources / list_prompts
    - 调用/读取/获取：call_tool / read_resource / get_prompt

    所有操作都是线程安全的（asyncio 单线程模型中不需要锁）。
    """

    def __init__(self):
        # 使用字典按名称/URI 存储，查找时间复杂度 O(1)
        self._tools: dict[str, ToolEntry] = {}  # 工具映射表：name → ToolEntry
        self._resources: dict[str, ResourceEntry] = {}  # 资源映射表：uri → ResourceEntry
        self._prompts: dict[str, PromptEntry] = {}  # 提示模板映射表：name → PromptEntry

    # ─── 工具操作 ─────────────────────────────────────────

    def register_tool(self, tool: MCPTool, handler: ToolHandler) -> None:
        """注册一个工具到注册中心。

        如果同名工具已存在，会被覆盖（后注册的优先）。

        Args:
            tool: 工具定义
            handler: 工具处理器函数
        """
        self._tools[tool.name] = ToolEntry(tool, handler)

    def list_tools(self) -> list[dict[str, Any]]:
        """获取所有已注册工具的定义列表（供 tools/list 使用）。

        Returns:
            工具定义字典列表
        """
        return [entry.to_dict() for entry in self._tools.values()]

    def get_tool(self, name: str) -> ToolEntry | None:
        """按名称获取工具条目。

        Args:
            name: 工具名称

        Returns:
            ToolEntry 或 None（如果工具不存在）
        """
        return self._tools.get(name)

    def has_tool(self, name: str) -> bool:
        """检查工具是否存在。

        Args:
            name: 工具名称

        Returns:
            True 表示工具已注册
        """
        return name in self._tools

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> ToolResult:
        """调用一个已注册的工具并返回结果。

        支持同步和异步 handler：
        - 同步 handler 直接调用
        - 异步 handler 通过 await 执行（使用 inspect.isawaitable 检测）

        返回值处理：
        - ToolResult → 直接返回
        - dict → 序列化为 JSON 文本
        - list/dict → 序列化后返回
        - 其他类型 → 转为字符串文本

        Args:
            name: 工具名称
            arguments: 工具参数字典

        Returns:
            ToolResult 对象（成功或错误）
        """
        entry = self._tools.get(name)
        if entry is None:  # 工具不存在
            return ToolResult.error(f"Tool not found: {name}")

        try:
            result = entry.handler(**arguments)  # 以关键字参数形式传入

            # 支持同步和异步 handler 的自动检测
            import inspect
            if inspect.isawaitable(result):  # 如果是协程，await 等待
                result = await result

            # 根据返回值类型选择合适的包装方式
            if isinstance(result, ToolResult):  # 已经是 ToolResult，直接返回
                return result
            if isinstance(result, dict):  # 字典自动转 JSON 文本
                return ToolResult(content=[{"type": "text", "text": json.dumps(result)}])
            # 其他类型：dict/list 序列化，其他类型转字符串
            return ToolResult.text(json.dumps(result) if isinstance(result, (dict, list)) else str(result))
        except Exception as e:  # handler 执行过程中抛出异常
            return ToolResult.error(f"{type(e).__name__}: {e}")

    # ─── 资源操作 ─────────────────────────────────────

    def register_resource(self, resource: Resource, read_handler: Callable[[], str]) -> None:
        """注册一个静态资源。

        如果同 URI 的资源已存在，会被覆盖。

        Args:
            resource: 资源定义
            read_handler: 读取资源内容的处理器（无参数，返回字符串）
        """
        self._resources[resource.uri] = ResourceEntry(resource, read_handler)

    def list_resources(self) -> list[dict[str, Any]]:
        """获取所有已注册资源的定义列表（供 resources/list 使用）。

        Returns:
            资源定义字典列表
        """
        return [entry.to_dict() for entry in self._resources.values()]

    def read_resource(self, uri: str) -> str | None:
        """读取指定 URI 的资源内容。

        Args:
            uri: 资源 URI

        Returns:
            资源文本内容，如果资源不存在则返回 None
        """
        entry = self._resources.get(uri)
        if entry is None:  # 资源不存在
            return None
        return entry.read_handler()

    # ─── 提示模板操作 ───────────────────────────────────────

    def register_prompt(
        self,
        prompt: Prompt,
        get_handler: Callable[[dict[str, Any] | None], list[dict[str, Any]]],
    ) -> None:
        """注册一个提示模板。

        Args:
            prompt: 提示模板定义
            get_handler: 获取处理函数，接收可选参数返回消息列表
        """
        self._prompts[prompt.name] = PromptEntry(prompt, get_handler)

    def list_prompts(self) -> list[dict[str, Any]]:
        """获取所有已注册提示模板的定义列表（供 prompts/list 使用）。

        Returns:
            提示模板定义字典列表
        """
        return [entry.to_dict() for entry in self._prompts.values()]

    def get_prompt(self, name: str, arguments: dict[str, Any] | None = None) -> list[dict[str, Any]] | None:
        """获取指定名称的提示模板内容。

        Args:
            name: 提示模板名称
            arguments: 可选的模板参数

        Returns:
            消息列表，如果模板不存在则返回 None
        """
        entry = self._prompts.get(name)
        if entry is None:  # 模板不存在
            return None
        return entry.get_handler(arguments)