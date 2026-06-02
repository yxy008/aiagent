"""rlhf.stores.memory_store - 内存 RLHF 存储后端。

基于内存字典的线程安全反馈存储实现。
适合开发和测试环境。服务重启后数据丢失。
"""

from threading import Lock
from typing import Any

from src.rlhf.stores.base import RLHFStore
from src.rlhf.types import Feedback, FeedbackStatus, PreferencePair, RatingType


class InMemoryRLHFStore(RLHFStore):
    """线程安全的内存反馈存储。

    使用 threading.Lock 保护内部字典的并发访问。
    支持从反馈数据中构建偏好对比对（用于 DPO 训练）。

    Attributes:
        _feedback: 内存字典，feedback_id → Feedback。
        _lock: 线程锁。
    """

    def __init__(self):
        self._feedback: dict[str, Feedback] = {}  # ID → Feedback 映射
        self._lock = Lock()  # 线程锁

    async def initialize(self) -> None:
        """初始化 —— 内存存储无需特殊操作。"""
        pass

    async def save(self, feedback: Feedback) -> None:
        """保存反馈记录到内存。

        Args:
            feedback: Feedback 对象。
        """
        with self._lock:
            self._feedback[feedback.id] = feedback  # 覆盖或新增

    async def get(self, feedback_id: str) -> Feedback | None:
        """按 ID 获取反馈记录。

        Args:
            feedback_id: 反馈记录 ID。

        Returns:
            Feedback 对象或 None。
        """
        with self._lock:
            return self._feedback.get(feedback_id)

    async def query(self, session_id=None, status=None, limit=100, offset=0):
        """查询反馈记录 —— 支持按会话和状态过滤。

        Args:
            session_id: 可选，按会话过滤。
            status: 可选，按状态过滤。
            limit: 返回上限。
            offset: 分页偏移。

        Returns:
            匹配的 Feedback 列表，按 created_at 倒序。
        """
        with self._lock:
            results = list(self._feedback.values())  # 获取所有反馈的快照

        # 应用过滤条件
        if session_id:
            results = [f for f in results if f.session_id == session_id]
        if status:
            results = [f for f in results if f.status.value == status]

        results.sort(key=lambda f: f.created_at, reverse=True)  # 按创建时间倒序
        return results[offset:offset + limit]  # 分页

    async def build_preference_pairs(self, min_score_delta=1.0, limit=1000):
        """从存储的反馈中构建偏好对比对。

        算法：
        1. 筛选有评分的反馈
        2. 按 user_query 的前 200 字符分组（近似相同问题）
        3. 每组内取最高分和最低分作为对比对
        4. 过滤评分差异 >= min_score_delta 的对

        Args:
            min_score_delta: 最小评分差异阈值。
            limit: 最大返回对数。

        Returns:
            PreferencePair 列表。
        """
        with self._lock:
            feedbacks = [f for f in self._feedback.values() if f.rating.score is not None]  # 仅取有评分的

        # 按 user_query 前 200 字符分组（近似相同问题匹配）
        by_query: dict[str, list[Feedback]] = {}
        for f in feedbacks:
            key = f.user_query[:200]  # 截断用于分组
            by_query.setdefault(key, []).append(f)

        pairs: list[PreferencePair] = []
        for query, items in by_query.items():
            if len(items) < 2:
                continue  # 同一问题至少需要 2 条反馈才能形成对比对
            items.sort(key=lambda f: f.rating.score or 0, reverse=True)  # 按评分降序
            best = items[0]   # 最高分 = chosen
            worst = items[-1]  # 最低分 = rejected
            delta = (best.rating.score or 0) - (worst.rating.score or 0)  # 评分差异
            if delta >= min_score_delta:
                pairs.append(PreferencePair(
                    prompt=best.user_query,
                    chosen=best.agent_response,
                    rejected=worst.agent_response,
                    chosen_score=best.rating.score or 0,
                    rejected_score=worst.rating.score or 0,
                    source="human_feedback",
                    metadata={
                        "best_session_id": best.session_id,
                        "worst_session_id": worst.session_id,
                        "score_delta": delta,
                    },
                ))
            if len(pairs) >= limit:
                break  # 达到上限后停止

        return pairs

    async def stats(self):
        """计算反馈统计信息。

        Returns:
            包含以下统计字段的字典：
            - total_feedback: 总反馈数
            - average_score: 平均评分
            - score_distribution: 评分分布（1-5 各区间计数）
            - thumbs_up / thumbs_down: 点赞/点踩数
            - pending_review: 待审核数
            - sessions_with_feedback: 有反馈的会话数
        """
        with self._lock:
            all_feedback = list(self._feedback.values())

        scores = [f.rating.score for f in all_feedback if f.rating.score is not None]
        thumbs_up = sum(1 for f in all_feedback if f.rating.rating_type == RatingType.THUMBS and f.rating.score == 1.0)
        thumbs_down = sum(1 for f in all_feedback if f.rating.rating_type == RatingType.THUMBS and f.rating.score == 0.0)

        return {
            "total_feedback": len(all_feedback),
            "average_score": round(sum(scores) / len(scores), 2) if scores else 0,
            "score_distribution": {
                "1": sum(1 for s in scores if s < 2),      # 1 分区间：[1.0, 2.0)
                "2": sum(1 for s in scores if 2 <= s < 3),  # 2 分区间：[2.0, 3.0)
                "3": sum(1 for s in scores if 3 <= s < 4),  # 3 分区间：[3.0, 4.0)
                "4": sum(1 for s in scores if 4 <= s < 5),  # 4 分区间：[4.0, 5.0)
                "5": sum(1 for s in scores if s >= 5),      # 5 分区间：>= 5.0
            },
            "thumbs_up": thumbs_up,
            "thumbs_down": thumbs_down,
            "pending_review": sum(1 for f in all_feedback if f.status == FeedbackStatus.PENDING),
            "sessions_with_feedback": len(set(f.session_id for f in all_feedback)),
        }

    async def close(self) -> None:
        """关闭 —— 内存存储无需特殊清理。"""
        pass