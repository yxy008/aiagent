"""rlhf.preference_dataset - 偏好数据集构建与导出。

将收集的人类反馈数据转换为可用于 DPO/RLHF 训练的偏好对比数据集。
支持三种导出格式：

1. HuggingFace TRL 格式: 用于 DPOTrainer 训练
   {"prompt": "...", "chosen": "...", "rejected": "..."}
   自动按 train/eval 切分（默认 90%/10%）

2. OpenAI 微调格式: 用于 OpenAI API 微调
   {"messages": [{"role": "user", "content": prompt},
                 {"role": "assistant", "content": chosen}]}

3. 通用 JSONL 格式: 包含评分元数据的原始格式
   完整的 PreferencePair 序列化，含 score 和 metadata
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Any

import structlog

from src.rlhf.stores.base import RLHFStore
from src.rlhf.types import Feedback, PreferencePair, RatingType

logger = structlog.get_logger(__name__)


class PreferenceDataset:
    """从收集的反馈数据构建并导出偏好数据集。

    核心功能：
    - 从存储后端提取偏好对比对
    - 按最小评分差异过滤
    - 导出到多种训练格式

    Attributes:
        store: RLHF 存储后端，用于读取原始反馈数据。
    """

    def __init__(self, store: RLHFStore):
        self.store = store

    async def build_pairs(
        self,
        min_score_delta: float = 1.0,
        limit: int = 1000,
    ) -> list[PreferencePair]:
        """从存储的反馈数据中构建偏好对比对。

        Args:
            min_score_delta: 最小评分差异阈值 —— 只有 chosen 和 rejected
                             的评分差 >= 此值时才会被包含。
            limit: 最大返回对数。

        Returns:
            PreferencePair 列表。
        """
        return await self.store.build_preference_pairs(min_score_delta, limit)

    async def export_huggingface(
        self,
        output_path: str = "data/preference_dataset",
        min_score_delta: float = 1.0,
        limit: int = 1000,
        train_split: float = 0.9,
    ) -> dict[str, str]:
        """导出为 HuggingFace TRL 兼容格式。

        生成文件：
        - train.jsonl: 训练集（默认 90%）
        - eval.jsonl: 评估集（默认 10%）

        每条记录格式：{"prompt": ..., "chosen": ..., "rejected": ...}

        Args:
            output_path: 输出目录路径。
            min_score_delta: 最小评分差异。
            limit: 最大对数。
            train_split: 训练集占比（0.0~1.0）。

        Returns:
            {"train": 训练集路径, "eval": 评估集路径}。
        """
        pairs = await self.build_pairs(min_score_delta, limit)
        split_idx = int(len(pairs) * train_split)  # 计算训练/评估切分点
        train_pairs = pairs[:split_idx]
        eval_pairs = pairs[split_idx:]

        os.makedirs(output_path, exist_ok=True)

        train_path = os.path.join(output_path, "train.jsonl")
        eval_path = os.path.join(output_path, "eval.jsonl")

        for path, data in [(train_path, train_pairs), (eval_path, eval_pairs)]:
            with open(path, "w", encoding="utf-8") as f:
                for pair in data:
                    d = pair.to_dict()
                    # HuggingFace TRL 期望的字段名
                    record = {
                        "prompt": d["prompt"],
                        "chosen": d["chosen"],
                        "rejected": d["rejected"],
                    }
                    f.write(json.dumps(record, ensure_ascii=False) + "\n")

        logger.info(
            "rlhf.export_huggingface",
            train=len(train_pairs),
            eval=len(eval_pairs),
            output=output_path,
        )

        return {"train": train_path, "eval": eval_path}

    async def export_openai(
        self,
        output_path: str = "data/openai_finetune.jsonl",
        min_score_delta: float = 1.0,
        limit: int = 1000,
    ) -> str:
        """导出为 OpenAI 微调 JSONL 格式。

        每条记录格式：
        {"messages": [
            {"role": "user", "content": prompt},
            {"role": "assistant", "content": chosen}
        ]}

        Args:
            output_path: 输出文件路径。
            min_score_delta: 最小评分差异。
            limit: 最大对数。

        Returns:
            输出文件的绝对路径。
        """
        pairs = await self.build_pairs(min_score_delta, limit)

        os.makedirs(os.path.dirname(output_path), exist_ok=True)

        with open(output_path, "w", encoding="utf-8") as f:
            for pair in pairs:
                record = {
                    "messages": [
                        {"role": "user", "content": pair.prompt},      # 用户原始问题
                        {"role": "assistant", "content": pair.chosen},  # 优选响应
                    ],
                }
                f.write(json.dumps(record, ensure_ascii=False) + "\n")

        logger.info("rlhf.export_openai", pairs=len(pairs), output=output_path)
        return output_path

    async def export_jsonl(
        self,
        output_path: str = "data/preference_pairs.jsonl",
        min_score_delta: float = 1.0,
        limit: int = 1000,
    ) -> str:
        """导出为通用 JSONL 格式（包含完整评分元数据）。

        每条记录包含 PreferencePair 的所有字段，
        包括 chosen_score、rejected_score、source、metadata 等。

        Args:
            output_path: 输出文件路径。
            min_score_delta: 最小评分差异。
            limit: 最大对数。

        Returns:
            输出文件的绝对路径。
        """
        pairs = await self.build_pairs(min_score_delta, limit)

        os.makedirs(os.path.dirname(output_path), exist_ok=True)

        with open(output_path, "w", encoding="utf-8") as f:
            for pair in pairs:
                f.write(json.dumps(pair.to_dict(), ensure_ascii=False) + "\n")

        logger.info("rlhf.export_jsonl", pairs=len(pairs), output=output_path)
        return output_path

    async def export_all(
        self,
        output_dir: str = "data/",
        min_score_delta: float = 1.0,
        limit: int = 1000,
    ) -> dict[str, Any]:
        """一次性导出所有支持的格式。

        在 output_dir 下创建带时间戳的子目录，包含所有格式的输出文件。

        Args:
            output_dir: 输出根目录。
            min_score_delta: 最小评分差异。
            limit: 最大对数。

        Returns:
            包含各格式导出路径的字典。
        """
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")  # 时间戳
        base = os.path.join(output_dir, f"rlhf_export_{timestamp}")

        results = {}

        # HuggingFace TRL 格式
        hf_result = await self.export_huggingface(
            output_path=f"{base}_hf",
            min_score_delta=min_score_delta,
            limit=limit,
        )
        results["huggingface"] = hf_result

        # OpenAI 微调格式
        oai_path = await self.export_openai(
            output_path=f"{base}_openai.jsonl",
            min_score_delta=min_score_delta,
            limit=limit,
        )
        results["openai"] = oai_path

        # 通用 JSONL 格式
        jsonl_path = await self.export_jsonl(
            output_path=f"{base}_preferences.jsonl",
            min_score_delta=min_score_delta,
            limit=limit,
        )
        results["jsonl"] = jsonl_path

        return results