"""代码仓库工具模块 - 搜索、读取和浏览项目代码。

本模块提供代码仓库的搜索和浏览能力，支持：
- 按关键词搜索代码文件内容
- 按文件路径读取代码
- 列出项目目录结构
"""

from __future__ import annotations

import os
import re
from fnmatch import fnmatch
from typing import Any

from src.tools.base import ToolDefinition


class CodeEngine:
    """代码搜索引擎，在项目目录下搜索、读取和浏览代码文件。

    安全限制：
    - 仅允许在项目根目录范围内操作
    - 禁止读取敏感配置文件（.env 等）
    """

    SENSITIVE_PATTERNS = [".env", "*.pem", "*.key", "*secret*", "*password*", "*.pkcs12"]

    def __init__(self, root_dir: str | None = None):
        """初始化代码搜索引擎。

        Args:
            root_dir: 项目根目录路径。为 None 时自动检测。
        """
        if root_dir:
            self.root_dir = os.path.abspath(root_dir)
        else:
            current = os.path.dirname(os.path.abspath(__file__))
            while current != os.path.dirname(current):
                if os.path.exists(os.path.join(current, ".git")) or os.path.exists(os.path.join(current, "pyproject.toml")):
                    break
                current = os.path.dirname(current)
            self.root_dir = current

    def _is_sensitive(self, filepath: str) -> bool:
        """检查文件是否为敏感文件。

        Args:
            filepath: 文件路径

        Returns:
            True 表示敏感文件，应禁止访问
        """
        basename = os.path.basename(filepath)
        for pattern in self.SENSITIVE_PATTERNS:
            if fnmatch(basename, pattern):
                return True
        return False

    def _is_safe_path(self, filepath: str) -> bool:
        """检查路径是否在项目根目录范围内。

        Args:
            filepath: 文件路径

        Returns:
            True 表示安全路径
        """
        abs_path = os.path.abspath(os.path.join(self.root_dir, filepath))
        root = os.path.abspath(self.root_dir)
        return abs_path.startswith(root) and not self._is_sensitive(abs_path)

    def search(
        self,
        query: str,
        path: str = "",
        file_pattern: str = "*.py",
        max_results: int = 20,
    ) -> dict[str, Any]:
        """在代码仓库中搜索关键词。

        使用正则表达式在文件中搜索匹配内容。

        Args:
            query: 搜索关键词或正则表达式
            path: 搜索子目录（相对于项目根目录，留空搜索全部）
            file_pattern: 文件匹配模式（如 "*.py", "*.yaml", "*.ts"）
            max_results: 最大返回结果数

        Returns:
            匹配结果列表及统计信息
        """
        search_dir = os.path.join(self.root_dir, path) if path else self.root_dir
        if not os.path.isdir(search_dir):
            return {"status": "error", "error": f"目录不存在: {path}"}

        if not self._is_safe_path(search_dir):
            return {"status": "error", "error": "禁止访问此路径"}

        results = []
        files_scanned = 0

        try:
            pattern = re.compile(query, re.IGNORECASE)
        except re.error:
            pattern = re.compile(re.escape(query), re.IGNORECASE)

        for root, dirs, files in os.walk(search_dir):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d != "__pycache__" and d not in ("node_modules", ".git", "venv", ".venv")]

            for fname in files:
                if not fnmatch(fname, file_pattern):
                    continue

                fpath = os.path.join(root, fname)
                if self._is_sensitive(fpath):
                    continue

                try:
                    with open(fpath, encoding="utf-8", errors="replace") as f:
                        for line_no, line in enumerate(f, 1):
                            if pattern.search(line):
                                rel_path = os.path.relpath(fpath, self.root_dir)
                                results.append({
                                    "file": rel_path,
                                    "line": line_no,
                                    "content": line.strip()[:200],
                                })
                                if len(results) >= max_results * 2:
                                    break
                    files_scanned += 1
                except Exception:
                    continue

                if len(results) >= max_results * 2:
                    break

            if len(results) >= max_results * 2:
                break

        total = len(results)
        results = results[:max_results]

        return {
            "status": "success",
            "results": results,
            "total_found": total,
            "max_results": max_results,
            "query": query,
            "files_scanned": files_scanned,
        }

    def read_file(self, filepath: str, start_line: int = 1, end_line: int = 0) -> dict[str, Any]:
        """读取项目代码文件的指定行范围。

        Args:
            filepath: 相对于项目根目录的文件路径
            start_line: 起始行号（从1开始）
            end_line: 结束行号（0表示文件末尾）

        Returns:
            文件内容及元信息
        """
        if not self._is_safe_path(filepath):
            return {"status": "error", "error": "禁止访问此文件"}

        full_path = os.path.join(self.root_dir, filepath)
        if not os.path.isfile(full_path):
            return {"status": "error", "error": f"文件不存在: {filepath}"}

        if self._is_sensitive(full_path):
            return {"status": "error", "error": "禁止访问敏感文件"}

        try:
            with open(full_path, encoding="utf-8", errors="replace") as f:
                lines = f.readlines()
        except Exception as e:
            return {"status": "error", "error": str(e)}

        total_lines = len(lines)
        if end_line <= 0 or end_line > total_lines:
            end_line = total_lines

        if start_line < 1:
            start_line = 1
        if start_line > total_lines:
            return {"status": "error", "error": f"起始行 {start_line} 超出文件总行数 {total_lines}"}

        selected = lines[start_line - 1 : end_line]
        content = "".join(selected)

        return {
            "status": "success",
            "file": filepath,
            "total_lines": total_lines,
            "start_line": start_line,
            "end_line": end_line,
            "lines_returned": len(selected),
            "content": content,
        }

    def list_dir(self, path: str = "", max_depth: int = 3) -> dict[str, Any]:
        """列出项目目录结构。

        Args:
            path: 相对于项目根目录的子目录
            max_depth: 最大深度（防止输出过多）

        Returns:
            目录树结构
        """
        target = os.path.join(self.root_dir, path) if path else self.root_dir
        if not os.path.isdir(target):
            return {"status": "error", "error": f"目录不存在: {path}"}

        if not self._is_safe_path(target):
            return {"status": "error", "error": "禁止访问此路径"}

        def _walk(dir_path: str, depth: int) -> list[dict[str, Any]]:
            if depth > max_depth:
                return [{"name": "...", "type": "truncated"}]
            items = []
            try:
                entries = sorted(os.listdir(dir_path))
            except PermissionError:
                return [{"name": "[权限不足]", "type": "error"}]

            for entry in entries:
                if entry.startswith(".") and entry != ".env.example":
                    continue
                if entry in ("__pycache__", "node_modules", "venv", ".venv", ".git"):
                    continue

                full = os.path.join(dir_path, entry)
                is_dir = os.path.isdir(full)
                item = {
                    "name": entry,
                    "type": "directory" if is_dir else "file",
                }
                if is_dir and depth < max_depth:
                    item["children"] = _walk(full, depth + 1)
                elif not is_dir:
                    try:
                        item["size"] = os.path.getsize(full)
                    except OSError:
                        pass
                items.append(item)

            return items

        tree = _walk(target, 1)
        rel_path = os.path.relpath(target, self.root_dir)
        return {
            "status": "success",
            "path": rel_path if rel_path != "." else "/",
            "items": tree,
            "total_items": len(tree),
        }


_engine = CodeEngine()


async def search_code(query: str, path: str = "", file_pattern: str = "*.py", max_results: int = 20) -> dict[str, Any]:
    """搜索代码仓库。"""
    return _engine.search(query=query, path=path, file_pattern=file_pattern, max_results=max_results)


async def read_code_file(filepath: str, start_line: int = 1, end_line: int = 0) -> dict[str, Any]:
    """读取代码文件。"""
    return _engine.read_file(filepath=filepath, start_line=start_line, end_line=end_line)


async def list_code_dir(path: str = "", max_depth: int = 3) -> dict[str, Any]:
    """列出代码目录结构。"""
    return _engine.list_dir(path=path, max_depth=max_depth)


code_search_tool = ToolDefinition(
    name="code_search",
    description="在项目代码仓库中搜索关键词或正则表达式。返回匹配的文件路径、行号和内容。用于查找函数定义、类引用、配置项等。",
    parameters={
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "搜索关键词或正则表达式"},
            "path": {"type": "string", "description": "搜索子目录（相对于项目根目录，留空则搜索全部）", "default": ""},
            "file_pattern": {"type": "string", "description": "文件匹配模式（如 *.py, *.yaml, *.ts）", "default": "*.py"},
            "max_results": {"type": "integer", "description": "最大返回结果数（默认20）", "default": 20},
        },
        "required": ["query"],
    },
    handler=search_code,
    metadata={
        "category": "data",
        "display_name": "代码搜索",
        "description_zh": "在项目代码仓库中搜索关键词或正则表达式，返回匹配的文件路径和内容",
        "category_zh": "数据",
        "cost_estimate_usd": 0.0,
        "timeout_ms": 15000,
        "max_retries": 1,
        "requires_auth": False,
        "parallelizable": True,
        "sandbox_required": False,
        "risk_level": "low",
    },
)

code_read_tool = ToolDefinition(
    name="code_read",
    description="读取项目代码文件的指定行范围。用于查看函数实现、类定义、配置文件等完整内容。",
    parameters={
        "type": "object",
        "properties": {
            "filepath": {"type": "string", "description": "相对于项目根目录的文件路径"},
            "start_line": {"type": "integer", "description": "起始行号（从1开始，默认1）", "default": 1},
            "end_line": {"type": "integer", "description": "结束行号（0表示文件末尾）", "default": 0},
        },
        "required": ["filepath"],
    },
    handler=read_code_file,
    metadata={
        "category": "data",
        "display_name": "代码阅读",
        "description_zh": "读取项目代码文件的指定行范围，查看函数实现、类定义等",
        "category_zh": "数据",
        "cost_estimate_usd": 0.0,
        "timeout_ms": 5000,
        "max_retries": 0,
        "requires_auth": False,
        "parallelizable": True,
        "sandbox_required": False,
        "risk_level": "low",
    },
)

code_list_tool = ToolDefinition(
    name="code_list",
    description="列出项目代码目录结构。返回文件和子目录的树形结构，包含文件大小信息。用于了解项目组织结构和定位文件。",
    parameters={
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "相对于项目根目录的子目录路径", "default": ""},
            "max_depth": {"type": "integer", "description": "最大目录深度（默认3）", "default": 3},
        },
        "required": [],
    },
    handler=list_code_dir,
    metadata={
        "category": "data",
        "display_name": "代码目录",
        "description_zh": "列出项目代码目录结构，返回文件和子目录的树形结构",
        "category_zh": "数据",
        "cost_estimate_usd": 0.0,
        "timeout_ms": 10000,
        "max_retries": 0,
        "requires_auth": False,
        "parallelizable": True,
        "sandbox_required": False,
        "risk_level": "low",
    },
)