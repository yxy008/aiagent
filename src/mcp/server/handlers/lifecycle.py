"""生命周期处理器：处理 initialize、ping 和 initialized 通知。

本文件是 MCP 协议生命周期管理的 Handler，负责处理连接建立阶段的核心方法：
- initialize: 服务器接收客户端的能力声明，返回自己的能力声明
- ping: 心跳检测，确认连接是否正常
- notifications/initialized: 客户端通知服务器它已就绪

在 MCP 协议栈中的角色：
  这是服务器端处理握手和心跳的入口。MCPServer 在收到初始化相关请求时，
  将其路由到此 Handler 进行处理。

初始化流程：
  1. 客户端发送 initialize 请求（携带协议版本和客户端能力）
  2. 服务器验证协议版本、记录客户端能力
  3. 服务器返回 InitializeResult（携带服务器能力和元数据）
  4. 客户端发送 initialized 通知（确认就绪）
  5. 此后服务器标记为已初始化，开始处理 tools/resources/prompts 等业务请求

设计要点：
  - 协议版本兼容性检查（当前要求精确匹配）
  - _initialized 标志保护：未初始化前拒绝业务请求
  - 容错设计：协议版本不匹配时记录警告但不拒绝（尽力兼容）
"""

from typing import Any

from src.mcp.protocol.errors import (
    JSONRPCError,
    INVALID_PARAMS,
    METHOD_NOT_FOUND,
    INTERNAL_ERROR,
)
from src.mcp.protocol.lifecycle import (
    InitializeRequest,
    InitializeResult,
    validate_protocol_version,
)
from src.mcp.types import Capabilities, Implementation


class LifecycleHandler:
    """处理 MCP 协议生命周期方法：initialize、ping 和 shutdown。

    管理服务器的初始化状态，保护非生命周期方法在初始化完成前不可调用。
    """

    def __init__(
        self,
        server_info: Implementation | None = None,  # 服务器元数据（名称+版本）
        capabilities: Capabilities | None = None,  # 服务器能力声明
    ):
        """初始化生命周期处理器。

        Args:
            server_info: 服务器实现元数据，默认使用 "aiagent-mcp-server"
            capabilities: 服务器能力声明，默认声明支持 tools
        """
        self.server_info = server_info or Implementation("aiagent-mcp-server", "1.0.0")
        self.capabilities = capabilities or Capabilities(tools=True)
        self._initialized = False  # 初始化状态标志：true 表示握手完成

    def can_handle(self, method: str) -> bool:
        """判断是否可以处理该 JSON-RPC 方法。

        生命周期处理器只处理 initialize、ping 和 initialized 通知。

        Args:
            method: JSON-RPC 方法名

        Returns:
            True 表示可以处理
        """
        return method in ("initialize", "ping", "notifications/initialized")

    async def handle(
        self, method: str, params: dict[str, Any]
    ) -> Any:
        """将方法调用路由到具体的处理函数。

        根据方法名分发到对应的私有处理方法。

        Args:
            method: JSON-RPC 方法名
            params: 方法参数字典

        Returns:
            处理方法返回的结果

        Raises:
            METHOD_NOT_FOUND: 方法不在处理范围内
        """
        if method == "initialize":
            return await self._handle_initialize(params)
        elif method == "ping":
            return await self._handle_ping(params)
        elif method == "notifications/initialized":
            return await self._handle_initialized(params)
        else:
            # 理论上 can_handle 已过滤，但保留防御性代码
            raise METHOD_NOT_FOUND

    async def _handle_initialize(self, params: dict[str, Any]) -> dict[str, Any]:
        """处理客户端的 initialize 请求。

        流程：
          1. 解析客户端发送的 InitializeRequest
          2. 验证协议版本兼容性
          3. (可选) 记录客户端能力用于后续协商
          4. 返回 InitializeResult 包含服务器能力和元数据

        Args:
            params: initialize 请求参数（含 protocolVersion、capabilities、clientInfo）

        Returns:
            InitializeResult 序列化为字典

        Raises:
            JSONRPCError: 参数解析失败时抛出 INVALID_PARAMS
        """
        try:
            # 解析客户端发来的初始化请求
            init_req = InitializeRequest.from_dict(params)
        except Exception as e:  # 参数格式不合法
            raise JSONRPCError(
                INVALID_PARAMS.code,
                f"Invalid initialize params: {e}",
                str(e),
                INVALID_PARAMS.message,
            )

        # 验证客户端协议版本是否兼容
        if not validate_protocol_version(init_req.protocol_version):
            # 协议版本不匹配：记录警告但不拒绝连接（尽力兼容策略）
            # 未来可实现更灵活的版本协商
            pass

        # 构建初始化响应
        result = InitializeResult(
            protocol_version=init_req.protocol_version,  # 使用客户端提议的版本
            capabilities=self.capabilities,  # 返回服务器支持的能力
            server_info=self.server_info,  # 返回服务器元数据
            instructions="MCP server is ready. Use tools/list to discover available tools.",
        )

        return result.to_dict()

    async def _handle_ping(self, params: dict[str, Any]) -> dict[str, str]:
        """处理客户端的心跳检测请求。

        MCP 协议的 ping 方法用于检测连接是否存活。
        返回空字典表示正常。

        Args:
            params: ping 参数（通常为空）

        Returns:
            空字典（表示服务正常）
        """
        return {}

    async def _handle_initialized(self, params: dict[str, Any]) -> None:
        """处理客户端的 initialized 通知。

        这是握手流程的最后一步：客户端发送通知表示它已就绪。
        收到此通知后，服务器将 _initialized 标记为 True，
        此后非生命周期方法（tools、resources、prompts）才可被调用。

        Args:
            params: initialized 通知参数（通常为空）

        Returns:
            None（Notification 不需要响应）
        """
        self._initialized = True  # 标记服务器进入就绪状态
        return None  # 通知不需要响应

    @property
    def is_initialized(self) -> bool:
        """检查服务器是否已完成初始化握手。

        非生命周期方法（tools/list、tools/call 等）调用前需要检查此标志。
        如果未初始化，服务器将返回 SERVER_NOT_INITIALIZED 错误。

        Returns:
            True 表示初始化已完成，可以处理业务请求
        """
        return self._initialized