"""客户端能力发现与协商。

本文件提供了客户端能力协商的工具函数。
在 MCP 初始化握手阶段，客户端和服务器互相交换能力声明，
本模块帮助协商出双方共同支持的能力子集。

协商策略：
  - 取客户端和服务器能力声明的交集
  - 如果客户端未声明任何能力，则接受服务器的全部能力
  - 只保留两边都支持的能力

在 MCP 协议栈中的角色：
  能力协商是 MCP 握手的一部分，确保客户端只使用服务器支持的功能。
  虽然当前 MCPClient 的实现中能力协商较简单（直接记录服务器能力），
  但更复杂的场景下需要根据协商结果来限制可用的方法调用。
"""

from typing import Any

from src.mcp.types import Capabilities
from src.mcp.protocol.lifecycle import InitializeRequest, InitializeResult, MCP_PROTOCOL_VERSION


def negotiate_capabilities(
    server_caps: dict[str, Any],  # 服务器声明的能力字典
    client_caps: dict[str, Any] | None = None,  # 客户端声明的能力字典（可选）
) -> dict[str, Any]:
    """协商客户端和服务器之间的共同能力。

    通过取交集的方式，确保客户端只使用双方都支持的能力。
    例如：服务器声明了 tools 和 prompts，但客户端只声明了 tools，
    则协商结果只包含 tools。

    协商算法：
      1. 如果客户端未声明能力 → 接受服务器的全部能力
      2. 否则 → 只保留两边都存在的 key

    Args:
        server_caps: 服务器能力字典（如 {"tools": {}, "prompts": {}}）
        client_caps: 客户端能力字典，None 表示无条件接受服务器能力

    Returns:
        共同支持的能力字典（交集）
    """
    if client_caps is None:  # 客户端未声明能力限制，接受全部
        return server_caps

    common: dict[str, Any] = {}
    for key in server_caps:
        if key in client_caps:  # 只保留双方都支持的能力
            common[key] = server_caps[key]

    return common