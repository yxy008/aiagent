"""日志工具模块 - 搜索和分析历史操作日志。

本模块提供操作日志的搜索和统计分析能力，支持按关键词、标签、时间范围
搜索历史操作日志，以及生成日志摘要统计。

数据源：默认从 FileAuditStore 产生的日志文件读取，支持 JSON Lines 格式。
"""

from __future__ import annotations

import json
import os
from collections import Counter
from datetime import datetime, timedelta
from typing import Any

from src.tools.base import ToolDefinition

DEFAULT_LOG_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "..", "logs")


class LogEngine:
    """日志搜索引擎，从 JSON Lines 日志文件中搜索和统计操作日志。

    支持的关键功能：
    - 按关键词搜索日志条目
    - 按标签（tool_name、action、status）过滤
    - 按时间范围过滤
    - 生成汇总统计（操作频率、错误率、工具使用分布）
    """

    def __init__(self, log_dir: str | None = None):
        """初始化日志搜索引擎。

        Args:
            log_dir: 日志文件目录路径。为 None 时使用默认路径。
        """
        self.log_dir = log_dir or DEFAULT_LOG_DIR
        if not os.path.isabs(self.log_dir):
            self.log_dir = os.path.abspath(self.log_dir)

    def _get_log_files(self, days: int = 7) -> list[str]:
        """获取最近 N 天的日志文件列表。

        Args:
            days: 回溯天数

        Returns:
            日志文件的绝对路径列表
        """
        files = []
        if not os.path.isdir(self.log_dir):
            return files

        cutoff = datetime.now() - timedelta(days=days)
        for fname in sorted(os.listdir(self.log_dir), reverse=True):
            fpath = os.path.join(self.log_dir, fname)
            if not os.path.isfile(fpath):
                continue
            if not fname.endswith((".json", ".jsonl", ".log")):
                continue
            mtime = datetime.fromtimestamp(os.path.getmtime(fpath))
            if mtime >= cutoff:
                files.append(fpath)
        return files

    def _parse_line(self, line: str) -> dict[str, Any] | None:
        """尝试将一行解析为 JSON 对象。

        Args:
            line: 原始文本行

        Returns:
            解析后的字典，或 None
        """
        line = line.strip()
        if not line:
            return None
        try:
            return json.loads(line)
        except json.JSONDecodeError:
            return None

    def search(
        self,
        keyword: str = "",
        tag: str = "",
        days: int = 7,
        limit: int = 50,
    ) -> dict[str, Any]:
        """搜索历史操作日志。

        支持组合过滤：关键词 + 标签 + 时间范围。

        Args:
            keyword: 搜索关键词（匹配日志内容、工具名、操作类型）
            tag: 按标签过滤（如 tool_name、action、status）
            days: 搜索最近 N 天的日志
            limit: 最多返回的条目数量

        Returns:
            匹配的日志条目列表及统计信息
        """
        results = []
        files = self._get_log_files(days)
        keyword_lower = keyword.lower()

        for fpath in files:
            try:
                with open(fpath, encoding="utf-8", errors="replace") as f:
                    for line in f:
                        entry = self._parse_line(line)
                        if entry is None:
                            continue

                        if keyword_lower:
                            text = json.dumps(entry, ensure_ascii=False).lower()
                            if keyword_lower not in text:
                                continue

                        if tag:
                            tag_lower = tag.lower()
                            found = False
                            for v in entry.values():
                                if isinstance(v, str) and tag_lower in v.lower():
                                    found = True
                                    break
                            if not found:
                                continue

                        results.append(entry)
                        if len(results) >= limit * 2:
                            break
            except Exception:
                continue

            if len(results) >= limit * 2:
                break

        total = len(results)
        results = results[:limit]

        return {
            "status": "success",
            "results": results,
            "total_found": total,
            "limit": limit,
            "keyword": keyword,
            "tag": tag,
            "days": days,
        }

    def summary(self, days: int = 7) -> dict[str, Any]:
        """生成日志摘要统计。

        统计内容：
        - 操作总数
        - 各工具使用频率分布
        - 各操作类型分布
        - 错误/成功率
        - 最活跃的时间段

        Args:
            days: 统计最近 N 天的日志

        Returns:
            汇总统计字典
        """
        files = self._get_log_files(days)
        total_entries = 0
        tool_counter: Counter = Counter()
        action_counter: Counter = Counter()
        status_counter: Counter = Counter()
        hour_counter: Counter = Counter()
        daily_counts: dict[str, int] = {}

        for fpath in files:
            try:
                with open(fpath, encoding="utf-8", errors="replace") as f:
                    for line in f:
                        entry = self._parse_line(line)
                        if entry is None:
                            continue
                        total_entries += 1

                        tool = entry.get("tool") or entry.get("tool_name") or entry.get("name", "unknown")
                        tool_counter[str(tool)] += 1

                        action = entry.get("action") or entry.get("event") or entry.get("type", "unknown")
                        action_counter[str(action)] += 1

                        status = entry.get("status") or entry.get("level", "unknown")
                        status_counter[str(status)] += 1

                        ts = entry.get("timestamp") or entry.get("time") or entry.get("@timestamp", "")
                        if ts:
                            try:
                                if isinstance(ts, str):
                                    dt = datetime.fromisoformat(ts.replace("Z", "+00:00").split("+")[0].split("[")[0])
                                else:
                                    dt = datetime.fromtimestamp(float(ts))
                                hour_counter[dt.hour] += 1
                                day_key = dt.strftime("%Y-%m-%d")
                                daily_counts[day_key] = daily_counts.get(day_key, 0) + 1
                            except (ValueError, TypeError):
                                pass
            except Exception:
                continue

        error_count = sum(v for k, v in status_counter.items() if k.lower() in ("error", "failed", "failure"))
        success_count = total_entries - error_count
        error_rate = round(error_count / max(total_entries, 1) * 100, 1)

        top_tools = tool_counter.most_common(10)
        top_actions = action_counter.most_common(10)
        peak_hours = hour_counter.most_common(5)
        daily_trend = sorted(daily_counts.items())

        return {
            "status": "success",
            "total_entries": total_entries,
            "days": days,
            "error_rate_pct": error_rate,
            "success_count": success_count,
            "error_count": error_count,
            "top_tools": [{"tool": t, "count": c} for t, c in top_tools],
            "top_actions": [{"action": a, "count": c} for a, c in top_actions],
            "peak_hours": [{"hour": h, "count": c} for h, c in peak_hours],
            "daily_trend": [{"date": d, "count": c} for d, c in daily_trend],
        }


_engine = LogEngine()


async def search_logs(keyword: str = "", tag: str = "", days: int = 7, limit: int = 50) -> dict[str, Any]:
    """搜索历史操作日志。"""
    return _engine.search(keyword=keyword, tag=tag, days=days, limit=limit)


async def get_log_summary(days: int = 7) -> dict[str, Any]:
    """获取日志摘要统计。"""
    return _engine.summary(days=days)


log_search_tool = ToolDefinition(
    name="log_search",
    description="搜索历史操作日志和 Agent 决策过程。支持按关键词、标签、时间范围搜索。可用于回顾之前的搜索行为、工具调用记录和决策链路。",
    parameters={
        "type": "object",
        "properties": {
            "keyword": {"type": "string", "description": "搜索关键词，匹配日志内容、工具名等", "default": ""},
            "tag": {"type": "string", "description": "按标签过滤（如工具名称、操作类型）", "default": ""},
            "days": {"type": "integer", "description": "搜索最近N天的日志（默认7）", "default": 7},
            "limit": {"type": "integer", "description": "最大返回条目数（默认50）", "default": 50},
        },
        "required": [],
    },
    handler=search_logs,
    metadata={
        "category": "data",
        "display_name": "日志搜索",
        "description_zh": "搜索历史操作日志和Agent决策过程，支持按关键词、标签、时间范围搜索",
        "category_zh": "数据",
        "cost_estimate_usd": 0.0,
        "timeout_ms": 10000,
        "max_retries": 1,
        "requires_auth": False,
        "parallelizable": True,
        "sandbox_required": False,
        "risk_level": "low",
    },
)

log_summary_tool = ToolDefinition(
    name="log_summary",
    description="生成操作日志摘要统计。返回操作总数、工具使用频率分布、错误率、活跃时间段等信息。用于了解 Agent 的整体运行状况和使用模式。",
    parameters={
        "type": "object",
        "properties": {
            "days": {"type": "integer", "description": "统计最近N天的日志（默认7）", "default": 7},
        },
        "required": [],
    },
    handler=get_log_summary,
    metadata={
        "category": "data",
        "display_name": "日志摘要",
        "description_zh": "生成操作日志摘要统计，返回操作总数、工具使用频率、错误率等",
        "category_zh": "数据",
        "cost_estimate_usd": 0.0,
        "timeout_ms": 10000,
        "max_retries": 1,
        "requires_auth": False,
        "parallelizable": True,
        "sandbox_required": False,
        "risk_level": "low",
    },
)