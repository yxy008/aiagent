"""rlhf.stores.file_store - 文件 RLHF 存储后端。

基于追加写入 JSONL 文件的持久化反馈存储。
内部使用 InMemoryRLHFStore 作为索引缓存，以提高查询性能。

读写策略：
- 写入：追加到 JSONL 文件 + 同步更新内存索引
- 读取：直接从内存索引查询
- 启动时：从 JSONL 文件加载全部记录到内存索引
"""

import json
import os
from threading import Lock
from typing import Any

from src.rlhf.stores.base import RLHFStore
from src.rlhf.types import Feedback, PreferencePair
from src.rlhf.stores.memory_store import InMemoryRLHFStore


class FileRLHFStore(RLHFStore):
    """基于 JSONL 文件的持久化 RLHF 反馈存储。

    采用"追加写入 + 内存索引"架构：
    - 每条反馈记录以单行 JSON 追加写入文件
    - 内存中维护 InMemoryRLHFStore 索引用于快速查询
    - 启动时自动从文件重建索引

    Attributes:
        file_path: JSONL 文件路径。
        _memory: 内存索引存储。
        _write_lock: 文件写入锁。
    """

    def __init__(self, file_path: str = "data/rlhf_feedback.jsonl"):
        self.file_path = file_path  # JSONL 文件路径
        self._memory = InMemoryRLHFStore()  # 内存索引
        self._write_lock = Lock()  # 文件写入锁（与 _memory 的锁独立）

    async def initialize(self) -> None:
        """初始化 —— 创建目录并从已有文件加载记录到内存索引。

        如果文件已存在，逐行读取 JSONL 文件并反序列化到内存索引。
        JSON 解析失败的行会被静默跳过。
        """
        os.makedirs(os.path.dirname(self.file_path), exist_ok=True)  # 确保目录存在
        # 加载已有记录到内存索引
        if os.path.exists(self.file_path):
            with open(self.file_path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        try:
                            data = json.loads(line)  # 解析 JSON 行
                            feedback = Feedback.from_dict(data)  # 反序列化
                            await self._memory.save(feedback)  # 加载到内存索引
                        except (json.JSONDecodeError, Exception):
                            continue  # 跳过损坏的行

    async def save(self, feedback: Feedback) -> None:
        """保存反馈 —— 追加写入文件并更新内存索引。

        Args:
            feedback: Feedback 对象。
        """
        await self._memory.save(feedback)  # 先更新内存索引
        with self._write_lock:
            with open(self.file_path, "a", encoding="utf-8") as f:
                # 追加单行 JSON，ensure_ascii=False 保证中文正常写入
                f.write(json.dumps(feedback.to_dict(), ensure_ascii=False) + "\n")
                f.flush()  # 立即刷盘，减少数据丢失风险

    async def get(self, feedback_id: str) -> Feedback | None:
        """按 ID 获取反馈记录 —— 从内存索引查询。

        Args:
            feedback_id: 反馈记录 ID。

        Returns:
            Feedback 对象或 None。
        """
        return await self._memory.get(feedback_id)

    async def query(self, session_id=None, status=None, limit=100, offset=0):
        """查询反馈记录 —— 委托给内存索引。

        Args:
            session_id: 可选，按会话过滤。
            status: 可选，按状态过滤。
            limit: 返回上限。
            offset: 分页偏移。

        Returns:
            匹配的 Feedback 列表。
        """
        return await self._memory.query(session_id, status, limit, offset)

    async def build_preference_pairs(self, min_score_delta=1.0, limit=1000):
        """构建偏好对比对 —— 委托给内存索引。

        Args:
            min_score_delta: 最小评分差异。
            limit: 最大返回对数。

        Returns:
            PreferencePair 列表。
        """
        return await self._memory.build_preference_pairs(min_score_delta, limit)

    async def stats(self):
        """获取反馈统计信息 —— 委托给内存索引。

        Returns:
            统计信息字典。
        """
        return await self._memory.stats()

    async def close(self) -> None:
        """关闭 —— 文件存储无需特殊清理。"""
        pass