"""observability.audit_stores.file_store - 文件审计存储后端。

基于追加写入的 JSON Lines（JSONL）文件实现审计存储。
每条审计事件作为一行独立的 JSON 对象写入文件，便于：
- 追加写入（不修改已有记录，保证不可变性）
- 日志轮转（配合 logrotate 等工具）
- 命令行查询（grep、jq 等）

适合开发环境和单节点部署。生产环境推荐使用 PostgresAuditStore。
"""

import json
import os
from typing import Any

import structlog

from src.observability.audit_stores.base import AuditStoreBackend

logger = structlog.get_logger(__name__)


class FileAuditStore(AuditStoreBackend):
    """基于追加写入 JSONL 文件的审计存储后端。

    特点：
    - 每条审计事件单独一行 JSON，保证原子性写入
    - 使用文件锁保证多线程写入安全
    - 查询时全量扫描（适合小规模数据，大规模建议用 PostgresAuditStore）
    """

    def __init__(self, file_path: str = "logs/audit.jsonl"):
        self.file_path = file_path  # 审计日志文件路径
        self._lock = __import__("threading").Lock()  # 写入锁，确保并发安全

    async def initialize(self) -> None:
        """初始化 —— 确保日志目录和文件存在。"""
        os.makedirs(os.path.dirname(self.file_path) or ".", exist_ok=True)  # 创建父目录
        if not os.path.exists(self.file_path):
            with open(self.file_path, "w", encoding="utf-8") as f:
                pass  # 创建空文件

    async def write(self, event: dict[str, Any]) -> None:
        """追加写入一条审计事件到 JSONL 文件。

        Args:
            event: 审计事件字典，将被序列化为单行 JSON。
        """
        try:
            with self._lock:
                with open(self.file_path, "a", encoding="utf-8") as f:
                    # ensure_ascii=False 保证 Unicode 字符（如中文）正常写入
                    f.write(json.dumps(event, ensure_ascii=False) + "\n")
        except Exception as e:
            logger.error("audit_file.write_error", error=str(e))

    async def write_batch(self, events: list[dict[str, Any]]) -> None:
        """批量写入审计事件 —— 逐条调用 write() 方法。

        Args:
            events: 审计事件列表。
        """
        for event in events:
            await self.write(event)

    async def query(
        self,
        filters: dict[str, Any] | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """查询审计事件 —— 顺序扫描 JSONL 文件。

        Args:
            filters: 可选的字段过滤条件。所有条件为 AND 关系。
            limit: 返回结果的最大数量。
            offset: 跳过的记录数（分页偏移）。

        Returns:
            匹配的审计事件列表，按写入顺序排列。
        """
        if not os.path.exists(self.file_path):
            return []  # 文件不存在则返回空列表
        results = []
        try:
            with open(self.file_path, "r", encoding="utf-8") as f:
                for i, line in enumerate(f):
                    if i < offset:
                        continue  # 跳过 offset 之前的行
                    if len(results) >= limit:
                        break  # 达到 limit 上限后停止
                    event = json.loads(line.strip())
                    if filters:
                        # 检查所有过滤条件是否匹配 —— AND 逻辑
                        if all(event.get(k) == v for k, v in filters.items()):
                            results.append(event)
                    else:
                        results.append(event)
        except Exception as e:
            logger.error("audit_file.read_error", error=str(e))
        return results

    async def close(self) -> None:
        """关闭 —— 文件存储无需特殊清理操作。"""
        pass