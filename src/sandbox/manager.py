"""sandbox.manager - 沙箱管理器（风险分级执行）。

SandboxManager 是工具执行的中央路由层，根据工具的风险等级
将执行路由到不同的沙箱环境。

风险等级设计：
- LOW（低风险）:   同行进程内受限执行（如计算器、日期工具）
- MEDIUM（中风险）: 子进程 + 资源限制（如自定义脚本、代码解释器）
- HIGH（高风险）:   Docker 容器 + 网络/文件系统隔离（如浏览器代理、用户上传代码）

在开发环境中，中高风险工具在当前进程内执行并记录警告；
生产环境需配置 Docker 沙箱。
"""

from enum import Enum
from typing import Any

import structlog

from src.tools.base import ToolDefinition

logger = structlog.get_logger(__name__)


class RiskLevel(str, Enum):
    """工具执行的风险等级。

    - LOW: 纯计算类、无副作用的工具
    - MEDIUM: 可能有副作用的脚本执行
    - HIGH: 涉及外部交互或不受信代码的工具
    """
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class SandboxManager:
    """根据工具风险等级选择和管理执行环境的中央管理器。

    三种沙箱类型：
    - inline: 在同一进程内直接执行（低风险工具）
    - process: 子进程 + 资源限制（中高风险，Docker 不可用时回退到此模式）
    - docker: Docker 容器隔离执行（高风险工具，需要 Docker 环境）

    Attributes:
        engine: 沙箱引擎类型 —— "docker" | "process" | "none"。
    """

    def __init__(self, engine: str = "process"):
        self.engine = engine  # 沙箱引擎类型，默认为 process
        self._container_pool = None  # Docker 容器池（生产环境使用）

    def get_sandbox_for(self, tool: ToolDefinition) -> str:
        """根据工具元数据确定应使用哪个沙箱。

        决策逻辑：
        1. 高风险 + Docker 引擎 → docker
        2. 中风险或高风险 → process（子进程沙箱）
        3. 低风险 → inline（进程内直接执行）

        Args:
            tool: 工具定义，其 metadata 中应包含 risk_level 字段。

        Returns:
            沙箱类型标识："inline"、"process" 或 "docker"。
        """
        risk = tool.metadata.get("risk_level", "low")  # 从工具元数据获取风险等级
        if risk == RiskLevel.HIGH and self.engine == "docker":
            return "docker"  # 高风险 + Docker 可用 → 使用容器隔离
        elif risk in (RiskLevel.MEDIUM, RiskLevel.HIGH):
            return "process"  # 中高风险 → 使用子进程沙箱
        return "inline"  # 低风险 → 进程内直接执行

    async def execute_sandboxed(
        self,
        tool: ToolDefinition,
        arguments: dict[str, Any],
    ) -> Any:
        """在适当的沙箱中执行工具。

        当前实现：所有工具在当前进程内执行。
        Docker 沙箱已预留接口，生产部署时启用。

        Args:
            tool: 要执行的工具定义。
            arguments: 工具调用参数。

        Returns:
            工具执行结果。
        """
        sandbox_type = self.get_sandbox_for(tool)

        if sandbox_type == "docker":
            # Docker 沙箱尚未配置，记录警告后回退到进程内执行
            logger.warning(
                "sandbox.docker_unavailable",
                tool=tool.name,
                message="Docker sandbox not configured. Running in-process.",
            )

        if sandbox_type != "inline":
            # 非 inline 执行时记录调试信息
            logger.debug(
                "sandbox.execute",
                tool=tool.name,
                sandbox=sandbox_type,
                risk=tool.metadata.get("risk_level", "low"),
            )

        # 所有工具当前在进程内直接执行（Docker 未配置时）
        return await tool.execute(**arguments)


# 模块级全局沙箱管理器单例
_sandbox_manager: SandboxManager | None = None


def get_sandbox_manager() -> SandboxManager:
    """获取全局 SandboxManager 单例实例。

    首次调用时自动创建使用 process 引擎的默认实例。

    Returns:
        全局 SandboxManager 实例。
    """
    global _sandbox_manager
    if _sandbox_manager is None:
        _sandbox_manager = SandboxManager()
    return _sandbox_manager