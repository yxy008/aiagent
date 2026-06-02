"""文件持久化会话存储后端 — 基于 JSON 文件的持久化实现。

每个会话保存为一个独立的 JSON 文件，存储在指定目录下。
适用于单机部署、开发和小规模生产场景。
重启后数据不丢失，无 TTL 过期机制（数据永久保存）。
"""

import json
import os
from pathlib import Path
from typing import Any

from src.memory.session_stores.base import SessionStoreBackend


class FileSessionStore(SessionStoreBackend):
    """基于文件系统的会话存储，每个会话一个 JSON 文件。

    文件命名规则: {session_id}.json
    目录结构: {base_dir}/sessions/
    """

    def __init__(self, base_dir: str | None = None):
        """初始化文件存储。

        参数:
            base_dir: 存储根目录，默认为项目根目录下的 data/sessions
        """
        if base_dir is None:
            base_dir = str(Path(__file__).parent.parent.parent.parent / "data" / "sessions")
        self._dir = Path(base_dir)
        self._dir.mkdir(parents=True, exist_ok=True)

    def _session_path(self, session_id: str) -> Path:
        """获取会话文件路径。"""
        return self._dir / f"{session_id}.json"

    async def initialize(self) -> None:
        """初始化操作，确保目录存在。"""
        self._dir.mkdir(parents=True, exist_ok=True)

    async def get(self, session_id: str) -> dict[str, Any] | None:
        """获取会话数据。

        参数:
            session_id: 会话唯一标识符

        返回:
            会话数据字典，不存在返回 None。
        """
        path = self._session_path(session_id)
        if not path.exists():
            return None
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            return None

    async def set(self, session_id: str, data: dict[str, Any], ttl_seconds: int | None = None) -> None:
        """存储会话数据到文件。

        参数:
            session_id: 会话唯一标识符
            data: 会话数据字典
            ttl_seconds: 忽略此参数，文件存储不过期
        """
        path = self._session_path(session_id)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    async def delete(self, session_id: str) -> bool:
        """删除会话文件。

        参数:
            session_id: 要删除的会话 ID

        返回:
            True 表示文件存在且已删除，False 表示不存在。
        """
        path = self._session_path(session_id)
        if path.exists():
            os.remove(path)
            return True
        return False

    async def exists(self, session_id: str) -> bool:
        """检查会话文件是否存在。

        参数:
            session_id: 会话 ID

        返回:
            True 表示文件存在。
        """
        return self._session_path(session_id).exists()

    async def list_sessions(self, user_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        """列出所有会话。

        参数:
            user_id: 可选的用户 ID 过滤条件
            limit: 最大返回数量

        返回:
            会话数据字典列表，按更新时间倒序排列。
        """
        sessions = []
        for path in self._dir.glob("*.json"):
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
                if user_id and data.get("user_id") != user_id:
                    continue
                sessions.append(data)
            except (json.JSONDecodeError, OSError):
                continue
        sessions.sort(key=lambda s: s.get("updated_at", ""), reverse=True)
        return sessions[:limit]

    async def close(self) -> None:
        """释放资源（文件存储无需特殊清理）。"""
        pass
