"""会话管理 API 端点测试模块。

测试 /sessions 端点列表、详情和删除功能。
"""

from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.routes.sessions import router as sessions_router


# =============================================================================
# Fixtures — 构建测试用的 FastAPI 应用和 Mock SessionStore
# =============================================================================


def _make_mock_message(role="user", content="测试消息"):
    """创建 mock 消息对象，模拟 src.agent.state.Message 结构。"""
    msg = MagicMock()
    msg.to_dict.return_value = {"role": role, "content": content}
    return msg


def _make_mock_session(session_id, created_at, updated_at, status, messages, metrics):
    """创建 mock SessionState 对象，模拟 src.agent.state.SessionState 结构。"""
    session = MagicMock()
    session.session_id = session_id
    session.created_at = created_at
    session.updated_at = updated_at
    session.status = status
    session.messages = messages
    session.metrics = metrics
    return session


@pytest.fixture
def mock_session_store():
    """创建 Mock SessionStore，模拟会话的列表、获取和删除操作。"""
    store = MagicMock()
    # 默认返回空会话列表
    store.list_sessions.return_value = []
    # 默认 get 返回 None（会话不存在）
    store.get.return_value = None
    # 默认 delete 返回 False（删除失败）
    store.delete.return_value = False
    return store


@pytest.fixture
def mock_agent_runtime(mock_session_store):
    """创建 Mock AgentRuntime，注入 mock 的 session_store。"""
    agent = MagicMock()
    agent.session_store = mock_session_store
    return agent


@pytest.fixture
def test_app(mock_agent_runtime):
    """构建最小 FastAPI 测试应用，注册 sessions 路由，注入 Mock AgentRuntime。"""
    app = FastAPI()
    app.include_router(sessions_router)
    app.state.agent = mock_agent_runtime
    return app


@pytest.fixture
def client(test_app):
    """基于测试应用创建的 FastAPI TestClient。"""
    return TestClient(test_app)


# =============================================================================
# TestSessionsList — 测试 GET /sessions
# =============================================================================


class TestSessionsList:
    """测试会话列表端点 GET /sessions。"""

    def test_empty_sessions_returns_200_with_empty_list(self, client):
        """空会话列表时返回 200，sessions 字段为空数组。"""
        response = client.get("/sessions")
        assert response.status_code == 200
        data = response.json()
        assert data["sessions"] == []

    def test_sessions_with_data_returns_correct_summary(self, client, mock_session_store):
        """有会话时返回正确的会话摘要列表，包含 session_id、created_at、status、message_count、title。"""
        mock_session_store.list_sessions.return_value = [
            {
                "session_id": "session-001",
                "created_at": "2024-01-01T10:00:00Z",
                "status": "active",
                "title": "查天气",
                "messages": [{"role": "user", "content": "hi"}] * 5,
            },
            {
                "session_id": "session-002",
                "created_at": "2024-01-02T14:30:00Z",
                "status": "archived",
                "title": "股票查询",
                "messages": [{"role": "user", "content": "hi"}] * 12,
            },
        ]

        response = client.get("/sessions")
        assert response.status_code == 200
        data = response.json()
        assert len(data["sessions"]) == 2

        session1 = data["sessions"][0]
        assert session1["session_id"] == "session-001"
        assert session1["created_at"] == "2024-01-01T10:00:00Z"
        assert session1["status"] == "active"
        assert session1["message_count"] == 5
        assert session1["title"] == "查天气"

        session2 = data["sessions"][1]
        assert session2["session_id"] == "session-002"
        assert session2["status"] == "archived"
        assert session2["message_count"] == 12
        assert session2["title"] == "股票查询"


# =============================================================================
# TestSessionDetail — 测试 GET /sessions/{session_id}
# =============================================================================


class TestSessionDetail:
    """测试会话详情端点 GET /sessions/{session_id}。"""

    def test_existing_session_returns_200_with_full_data(self, client, mock_session_store):
        """存在的会话应返回 200，包含完整的会话详情数据。"""
        mock_messages = [
            _make_mock_message("user", "你好"),
            _make_mock_message("assistant", "你好！有什么可以帮助你的？"),
            _make_mock_message("user", "今天天气怎么样？"),
        ]
        mock_metrics = {
            "total_iterations": 3,
            "total_input_tokens": 500,
            "total_output_tokens": 200,
            "total_cost_usd": 0.01,
            "tool_invocations": {"web_search": 1},
        }

        mock_session = _make_mock_session(
            session_id="session-001",
            created_at="2024-01-01T10:00:00Z",
            updated_at="2024-01-01T10:05:00Z",
            status="active",
            messages=mock_messages,
            metrics=mock_metrics,
        )
        mock_session_store.get.return_value = mock_session

        response = client.get("/sessions/session-001")
        assert response.status_code == 200
        data = response.json()
        assert data["session_id"] == "session-001"
        assert data["created_at"] == "2024-01-01T10:00:00Z"
        assert data["updated_at"] == "2024-01-01T10:05:00Z"
        assert data["status"] == "active"
        assert len(data["messages"]) == 3
        assert data["messages"][0]["role"] == "user"
        assert data["messages"][0]["content"] == "你好"
        assert data["messages"][1]["role"] == "assistant"
        assert data["metrics"]["total_iterations"] == 3
        assert data["metrics"]["total_input_tokens"] == 500

    def test_nonexistent_session_returns_404(self, client, mock_session_store):
        """不存在的会话应返回 404。"""
        mock_session_store.get.return_value = None

        response = client.get("/sessions/nonexistent-session-id")
        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()


# =============================================================================
# TestSessionDelete — 测试 DELETE /sessions/{session_id}
# =============================================================================


class TestSessionDelete:
    """测试会话删除端点 DELETE /sessions/{session_id}。"""

    def test_delete_existing_session_returns_200(self, client, mock_session_store):
        """删除存在的会话应返回 200，status 为 deleted。"""
        mock_session_store.delete.return_value = True

        response = client.delete("/sessions/session-to-delete")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "deleted"
        assert data["session_id"] == "session-to-delete"
        mock_session_store.delete.assert_called_once_with("session-to-delete")

    def test_delete_nonexistent_session_returns_404(self, client, mock_session_store):
        """删除不存在的会话应返回 404。"""
        mock_session_store.delete.return_value = False

        response = client.delete("/sessions/nonexistent-session-id")
        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()
        mock_session_store.delete.assert_called_once_with("nonexistent-session-id")