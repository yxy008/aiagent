"""MCP Tool Bridge — MCP 远程工具与本地方具的关键集成层。

本文件是 MCP 协议栈与 Agent 运行时之间的桥接层（Bridge Pattern）。
它的核心作用是让远程 MCP 工具对 Agent 运行时来说与本地工具完全无差别。

设计原理：
  MCPToolDefinition 继承自 ToolDefinition（本地工具基类），
  覆盖了 handler 属性，将其委托给 MCPClient.call_tool()。
  这样 ReAct 循环和 ToolRegistry 无需任何修改就可以使用远程 MCP 工具。

架构优势：
  - 零修改集成：Agent 运行时完全不需要感知 MCP 层
  - 透明代理：远程工具调用失败、错误处理全部由桥接层处理
  - 命名空间隔离：通过 namespace 前缀避免名称冲突

用法示例：
    client = MCPClient(transport)
    await client.connect()
    remote_tools = await client.list_tools()

    for remote_tool in remote_tools:
        local_def = MCPToolDefinition(client, remote_tool)
        runtime.register_tool(local_def)

    # 现在 Agent 可以像调用本地工具一样调用这些远程工具
    result = await runtime.chat("Look up customer C001")

工具命名规则：
  - 无 namespace: mcp_{remote_tool_name} 如 "mcp_lookup_customer"
  - 有 namespace: {namespace}_{remote_tool_name} 如 "crm_lookup_customer"

远程调用的返回值处理：
  - 单条文本内容 → 直接返回字符串
  - 多条文本内容 → 返回 {"content": [...], "texts": [...]}
  - 错误结果 → 返回 {"error": True, "message": "..."}
"""

from __future__ import annotations

from typing import Any

import structlog

from src.tools.base import ToolDefinition
from src.mcp.types import MCPTool, ToolResult
from src.mcp.client.client import MCPClient

logger = structlog.get_logger(__name__)


class MCPToolDefinition(ToolDefinition):
    """将远程 MCP 工具包装为本地 ToolDefinition。

    对 Agent 来说，这个工具与本地注册的其他工具没有区别——
    它看起来和行为上完全一样。只有 handler 内部知道调用会被
    代理到远程 MCP 服务器的 tools/call 方法。

    继承自 ToolDefinition。Schema 字段（name、description、parameters）
    来自远程服务器的 tools/list 响应。handler 被替换为 _mcp_handler，
    后者将调用代理到 MCPClient.call_tool()。
    """

    def __init__(self, mcp_client: MCPClient, remote_tool: MCPTool, namespace: str = ""):
        """初始化 MCP 工具定义包装器。

        Args:
            mcp_client: 已连接的 MCP 客户端实例
            remote_tool: 从服务器获取的远程工具定义
            namespace: 可选的命名空间前缀（如 "crm"）
        """
        # 构建本地工具名称：如果提供了命名空间则添加前缀，否则使用 "mcp_" 前缀
        local_name = f"{namespace}_{remote_tool.name}" if namespace else f"mcp_{remote_tool.name}"

        # 将 MCP 工具 schema 转换为本地 ToolDefinition schema
        super().__init__(
            name=local_name,
            description=remote_tool.description,
            parameters=remote_tool.input_schema,  # 输入参数 JSON Schema 直接传递
            handler=self._mcp_handler,  # handler 替换为远程代理
            metadata={
                "category": "mcp_remote",  # 分类标记为 MCP 远程工具
                "cost_estimate_usd": 0.0,  # 成本估算
                "timeout_ms": 30000,  # 超时 30 秒
                "max_retries": 1,  # 最多重试 1 次
                "requires_auth": False,
                "parallelizable": True,  # 可并行调用
                "sandbox_required": False,
                "risk_level": "low",
                # MCP 特定元数据
                "remote_server": mcp_client.server_info.name if mcp_client.server_info else "unknown",
                "remote_server_version": mcp_client.server_info.version if mcp_client.server_info else "",
                "remote_tool_name": remote_tool.name,  # 记录原始远程工具名
            },
        )

        self._mcp_client = mcp_client  # MCP 客户端引用
        self._remote_tool_name = remote_tool.name  # 远程工具原始名称

    async def _mcp_handler(self, **kwargs: Any) -> Any:
        """将工具调用代理到远程 MCP 服务器。

        这是整个桥接层最关键的方法 —— 它替换了普通的本地 handler，
        将调用委托给 MCPClient.call_tool()。

        返回值处理逻辑：
          - 远程返回错误 → 返回 {"error": True, "message": "..."}
          - 单条文本内容 → 直接返回字符串
          - 多条文本内容 → 返回 {"content": [...], "texts": [...]}

        Args:
            **kwargs: 工具参数字典，直接传递给远程工具

        Returns:
            工具执行结果（字符串或字典）
        """
        logger.info(
            "mcp.tool_bridge.calling",
            remote_tool=self._remote_tool_name,
            server=self.metadata.get("remote_server", "unknown"),
        )

        try:
            # 调用远程 MCP 服务器的工具
            result: ToolResult = await self._mcp_client.call_tool(
                self._remote_tool_name, kwargs
            )

            if result.is_error:  # 远程返回了错误
                # 从 content 中提取文本错误信息
                error_text = "".join(
                    c.get("text", "") for c in result.content if c.get("type") == "text"
                )
                return {"error": True, "message": error_text, "content": result.content}

            # 提取文本内容，进行智能返回值处理
            texts = [c.get("text", "") for c in result.content if c.get("type") == "text"]
            if len(texts) == 1:  # 单条文本：直接返回字符串（简化调用方处理）
                return texts[0]
            # 多条文本：返回结构化结果
            return {"content": result.content, "texts": texts}

        except Exception as e:  # 网络错误、超时等异常
            logger.error(
                "mcp.tool_bridge.error",
                remote_tool=self._remote_tool_name,
                error=str(e),
            )
            return {"error": True, "message": str(e)}

    @property
    def remote_tool_name(self) -> str:
        """获取远程工具的原始名称。

        Returns:
            远程工具名称
        """
        return self._remote_tool_name

    @property
    def mcp_client(self) -> MCPClient:
        """获取关联的 MCP 客户端实例。

        Returns:
            MCPClient 实例
        """
        return self._mcp_client


async def register_mcp_tools(
    mcp_client: MCPClient,  # 已连接的 MCP 客户端
    tool_registry: Any,  # 本地工具注册表
    namespace: str = "",  # 可选的命名空间前缀
    tool_filter: list[str] | None = None,  # 可选的工具白名单过滤
) -> list[str]:
    """发现并注册所有远程 MCP 工具到本地 ToolRegistry。

    这个函数是集成层的入口：连接 MCP 服务器后调用此函数，
    即可将所有远程工具自动注册到本地工具系统中。

    流程：
      1. 从 MCP 客户端获取远程工具列表
      2. 对每个工具创建 MCPToolDefinition 包装
      3. 注册到本地 tool_registry

    Args:
        mcp_client: 已连接的 MCP 客户端
        tool_registry: 本地 ToolRegistry（用于注册）
        namespace: 可选的命名空间前缀（如 "crm" → "crm_lookup_customer"）
        tool_filter: 可选的工具名称白名单（None 表示全部注册）

    Returns:
        已注册的工具名称列表
    """
    # 获取远程服务器上的所有工具
    remote_tools = await mcp_client.list_tools()
    registered: list[str] = []

    for remote_tool in remote_tools:
        # 如果指定了白名单，只注册白名单中的工具
        if tool_filter and remote_tool.name not in tool_filter:
            continue

        # 创建包装器并注册
        local_def = MCPToolDefinition(mcp_client, remote_tool, namespace=namespace)
        tool_registry.register(local_def)
        registered.append(local_def.name)

    logger.info(
        "mcp.tool_bridge.registered",
        count=len(registered),
        server=mcp_client.server_info.name if mcp_client.server_info else "unknown",
    )

    return registered