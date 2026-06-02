"""sandbox.process_sandbox - 子进程沙箱（资源限制执行）。

通过子进程执行 Python 代码，并施加资源限制：
- 内存限制（Linux/macOS 使用 setrlimit RLIMIT_AS）
- CPU 时间限制（Linux/macOS 使用 setrlimit RLIMIT_CPU）
- 执行超时控制（asyncio.wait_for）

在 Windows 上资源限制有限（需要通过 Job Objects 实现，当前未实现）。
提供 fallback 路径：在 Windows 上仅应用超时限制。
"""

import asyncio
import json
import os
import sys
from typing import Any

# 尝试导入 resource 模块（仅 Unix 系统可用）
try:
    import resource
    HAS_RESOURCE = True  # Unix 系统（Linux/macOS）支持 setrlimit
except ImportError:
    HAS_RESOURCE = False  # Windows 不支持 resource 模块

import structlog

logger = structlog.get_logger(__name__)


class ProcessSandbox:
    """子进程沙箱 —— 在独立的 Python 子进程中执行代码并限制资源。

    安全措施：
    1. 通过 setrlimit 限制内存和 CPU（Unix 系统）
    2. 通过 asyncio.wait_for 限制总执行时间
    3. 在独立子进程中执行，崩溃不影响主进程

    Attributes:
        memory_limit_mb: 内存上限（MB）。
        timeout_seconds: 执行超时（秒）。
    """

    def __init__(self, memory_limit_mb: int = 256, timeout_seconds: int = 30):
        self.memory_limit_mb = memory_limit_mb  # 内存上限（MB）
        self.timeout_seconds = timeout_seconds  # CPU 时间和总体超时

    async def run_python_code(self, code: str, input_data: dict[str, Any] | None = None) -> dict[str, Any]:
        """在受限制的子进程中执行 Python 代码。

        内部流程：
        1. 构建子进程启动命令（含资源限制代码）
        2. 通过 asyncio.create_subprocess_exec 启动子进程
        3. 将 input_data 作为 stdin JSON 传入
        4. 等待执行完成（含超时保护）
        5. 收集 stdout、stderr 和退出码

        Args:
            code: 要执行的 Python 源代码字符串。
            input_data: 可选的 JSON 可序列化输入数据，通过 stdin 传递给子进程。

        Returns:
            执行结果字典：
            - stdout: 标准输出（字符串）
            - stderr: 标准错误（字符串）
            - success: 是否成功（exit code == 0）
            - error: 错误信息（成功时为 None）
            - exit_code: 进程退出码
        """
        # 构建子进程 Python 命令 —— 包含资源限制逻辑的胶水代码
        args = [
            sys.executable,  # 使用当前 Python 解释器
            "-c",
            """
import json, sys
try:
    # 应用资源限制（仅 Unix 系统有效）
    import resource
    resource.setrlimit(resource.RLIMIT_AS, (%d * 1024 * 1024, %d * 1024 * 1024))
    resource.setrlimit(resource.RLIMIT_CPU, (%d, %d))
except (ImportError, ValueError):
    pass  # Windows 或权限不足时跳过资源限制

try:
    input_data = json.loads(sys.stdin.read()) if sys.stdin.readable() else {}
except Exception:
    input_data = {}

exec(%r)
"""
            % (
                self.memory_limit_mb,  # 内存软限制
                self.memory_limit_mb,  # 内存硬限制
                self.timeout_seconds,  # CPU 时间软限制
                self.timeout_seconds,  # CPU 时间硬限制
                code,  # 要执行的代码（通过 repr 安全嵌入）
            ),
        ]

        try:
            # 创建异步子进程
            proc = await asyncio.create_subprocess_exec(
                *args,
                stdin=asyncio.subprocess.PIPE,   # 用于传入 input_data
                stdout=asyncio.subprocess.PIPE,  # 捕获标准输出
                stderr=asyncio.subprocess.PIPE,  # 捕获标准错误
            )

            # 发送输入数据
            stdin_data = json.dumps(input_data or {}).encode()
            # 等待子进程完成，超时时间比内部限制多 5 秒（容错缓冲）
            stdout, stderr = await asyncio.wait_for(
                proc.communicate(input=stdin_data),
                timeout=self.timeout_seconds + 5,
            )

            return {
                "stdout": stdout.decode("utf-8", errors="replace"),  # 解码标准输出
                "stderr": stderr.decode("utf-8", errors="replace"),  # 解码标准错误
                "success": proc.returncode == 0,  # 退出码 0 表示成功
                "error": None if proc.returncode == 0 else stderr.decode("utf-8", errors="replace"),
                "exit_code": proc.returncode,
            }
        except asyncio.TimeoutError:
            proc.kill()  # 超时后强制终止子进程
            return {
                "stdout": "",
                "stderr": "",
                "success": False,
                "error": f"Execution timed out after {self.timeout_seconds}s",
            }
        except Exception as e:
            return {
                "stdout": "",
                "stderr": "",
                "success": False,
                "error": str(e),
            }