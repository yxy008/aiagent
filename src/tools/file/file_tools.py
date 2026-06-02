"""文件工具模块 - 读写本地文件系统。

本模块提供基础的文件读写能力，支持：
- 读取文件内容
- 写入文件内容

安全限制：
- 仅允许在指定的工作目录范围内操作
- 禁止覆盖已存在的文件（防止误操作）
- 限制写入文件大小
"""

from __future__ import annotations

import os
from fnmatch import fnmatch
from typing import Any

from src.tools.base import ToolDefinition


class FileEngine:
    """文件操作引擎，在安全边界内读写文件。

    安全策略：
    - 所有操作限制在配置的工作目录内
    - 禁止修改隐藏文件和敏感文件
    - 写入操作默认不覆盖已存在文件
    """

    MAX_WRITE_SIZE = 10 * 1024 * 1024  # 最大写入 10MB
    SENSITIVE_PATTERNS = [".env", "*.pem", "*.key", "*secret*", "*password*"]

    def __init__(self, work_dir: str | None = None):
        """初始化文件操作引擎。

        Args:
            work_dir: 允许操作的工作目录路径。为 None 时使用当前工作目录。
        """
        self.work_dir = os.path.abspath(work_dir or os.getcwd())

    def _is_sensitive(self, filepath: str) -> bool:
        """检查文件是否为敏感文件。

        Args:
            filepath: 文件路径

        Returns:
            True 表示敏感文件
        """
        basename = os.path.basename(filepath)
        for pattern in self.SENSITIVE_PATTERNS:
            if fnmatch(basename, pattern):
                return True
        return False

    def _is_safe_path(self, rel_path: str) -> bool:
        """检查相对路径是否在工作目录范围内。

        Args:
            rel_path: 相对路径

        Returns:
            True 表示安全路径
        """
        abs_path = os.path.normpath(os.path.join(self.work_dir, rel_path))
        norm_root = os.path.normpath(self.work_dir)
        return abs_path.startswith(norm_root) and not self._is_sensitive(abs_path)

    def read(self, filepath: str, encoding: str = "utf-8", max_lines: int = 500) -> dict[str, Any]:
        """读取文件内容。

        Args:
            filepath: 相对于工作目录的文件路径
            encoding: 文件编码
            max_lines: 最大读取行数（防止超大文件导致内存溢出）

        Returns:
            文件内容及元信息
        """
        if not self._is_safe_path(filepath):
            return {"status": "error", "error": "禁止访问此文件路径"}

        full_path = os.path.join(self.work_dir, filepath)
        if not os.path.isfile(full_path):
            return {"status": "error", "error": f"文件不存在: {filepath}"}

        try:
            file_size = os.path.getsize(full_path)
            with open(full_path, encoding=encoding, errors="replace") as f:
                lines = []
                for i, line in enumerate(f):
                    if i >= max_lines:
                        lines.append(f"... (文件过大，仅显示前 {max_lines} 行)")
                        break
                    lines.append(line)
                content = "".join(lines)
        except Exception as e:
            return {"status": "error", "error": str(e)}

        return {
            "status": "success",
            "file": filepath,
            "size_bytes": file_size,
            "lines": len(lines),
            "truncated": len(lines) > max_lines,
            "content": content,
        }

    def write(self, filepath: str, content: str, encoding: str = "utf-8", overwrite: bool = False) -> dict[str, Any]:
        """写入文件内容。

        Args:
            filepath: 相对于工作目录的文件路径
            content: 要写入的文本内容
            encoding: 文件编码
            overwrite: 是否允许覆盖已存在的文件

        Returns:
            写入结果
        """
        if not self._is_safe_path(filepath):
            return {"status": "error", "error": "禁止写入此文件路径"}

        if os.path.isabs(filepath) and not filepath.startswith(self.work_dir):
            return {"status": "error", "error": "禁止使用绝对路径写入工作目录外的文件"}

        full_path = os.path.join(self.work_dir, filepath)

        if os.path.exists(full_path) and not overwrite:
            return {"status": "error", "error": f"文件已存在: {filepath}，设置 overwrite=True 可覆盖"}

        content_bytes = content.encode(encoding)
        if len(content_bytes) > self.MAX_WRITE_SIZE:
            return {"status": "error", "error": f"内容大小 {len(content_bytes)} 字节超过最大限制 {self.MAX_WRITE_SIZE} 字节"}

        os.makedirs(os.path.dirname(full_path), exist_ok=True)

        try:
            with open(full_path, "w", encoding=encoding) as f:
                f.write(content)
            written_size = os.path.getsize(full_path)
        except Exception as e:
            return {"status": "error", "error": str(e)}

        return {
            "status": "success",
            "file": filepath,
            "size_bytes": written_size,
            "overwritten": overwrite,
        }


_engine = FileEngine()


async def read_file(filepath: str, encoding: str = "utf-8", max_lines: int = 500) -> dict[str, Any]:
    """读取文件内容。"""
    return _engine.read(filepath=filepath, encoding=encoding, max_lines=max_lines)


async def write_file(filepath: str, content: str, encoding: str = "utf-8", overwrite: bool = False) -> dict[str, Any]:
    """写入文件内容。"""
    return _engine.write(filepath=filepath, content=content, encoding=encoding, overwrite=overwrite)


file_read_tool = ToolDefinition(
    name="file_read",
    description="读取本地文件系统中的文件内容。可用于查看日志、配置、数据导出文件等。限制在工作目录范围内操作。",
    parameters={
        "type": "object",
        "properties": {
            "filepath": {"type": "string", "description": "相对于工作目录的文件路径"},
            "encoding": {"type": "string", "description": "文件编码（默认 utf-8）", "default": "utf-8"},
            "max_lines": {"type": "integer", "description": "最大读取行数（默认500）", "default": 500},
        },
        "required": ["filepath"],
    },
    handler=read_file,
    metadata={
        "category": "data",
        "display_name": "文件读取",
        "description_zh": "读取本地文件系统中的文件内容，限制在工作目录范围内",
        "category_zh": "数据",
        "cost_estimate_usd": 0.0,
        "timeout_ms": 10000,
        "max_retries": 1,
        "requires_auth": False,
        "parallelizable": True,
        "sandbox_required": True,
        "risk_level": "low",
    },
)

file_write_tool = ToolDefinition(
    name="file_write",
    description="将内容写入本地文件。用于保存分析结果、生成报告、导出数据等。默认不覆盖已有文件。",
    parameters={
        "type": "object",
        "properties": {
            "filepath": {"type": "string", "description": "相对于工作目录的文件路径"},
            "content": {"type": "string", "description": "要写入的文本内容"},
            "encoding": {"type": "string", "description": "文件编码（默认 utf-8）", "default": "utf-8"},
            "overwrite": {"type": "boolean", "description": "是否允许覆盖已存在的文件（默认 false）", "default": False},
        },
        "required": ["filepath", "content"],
    },
    handler=write_file,
    metadata={
        "category": "data",
        "display_name": "文件写入",
        "description_zh": "将内容写入本地文件，用于保存分析结果、生成报告、导出数据",
        "category_zh": "数据",
        "cost_estimate_usd": 0.0,
        "timeout_ms": 10000,
        "max_retries": 0,
        "requires_auth": False,
        "parallelizable": False,
        "sandbox_required": True,
        "risk_level": "medium",
    },
)