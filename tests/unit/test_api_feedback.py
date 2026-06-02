"""RLHF 反馈端点（/agent/feedback）的单元测试。

测试范围：
- POST /agent/feedback: 反馈提交端点（thumbs/stars/pairwise）
- GET /agent/feedback/list: 反馈列表查询端点（分页/筛选）
- GET /agent/feedback/stats: 反馈统计端点
"""

import pytest
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock, MagicMock

from src.api.app import create_app


# ═══════════════════════════════════════════════════════════════════════
# 模拟 Agent Runtime —— 为反馈端点测试提供可控的运行环境
# ═══════════════════════════════════════════════════════════════════════


def _make_mock_feedback(feedback_id, message_id, score, rating_type_str, status="pending"):
    """创建模拟的 Feedback 对象，供 query_feedback 返回。

    返回的 MagicMock 对象具有 to_dict() 方法，
    模拟 Feedback 类的序列化行为。
    """
    fb = MagicMock()
    fb.to_dict.return_value = {
        "id": feedback_id,
        "message_id": message_id,
        "rating": {"score": score, "rating_type": rating_type_str},
        "status": status,
    }
    return fb


@pytest.fixture
def mock_agent_feedback():
    """创建模拟的 AgentRuntime，默认不含 feedback_collector。

    各测试可按需设置 feedback_collector 及其方法的行为。
    """
    agent = MagicMock()
    agent.feedback_collector = None
    # rate_response 默认为 AsyncMock，返回 None（表示消息未找到）
    agent.rate_response = AsyncMock(return_value=None)
    return agent


@pytest.fixture
def client_feedback(mock_agent_feedback):
    """创建 FastAPI 测试客户端，注入模拟的 AgentRuntime。"""
    app = create_app()
    app.state.agent = mock_agent_feedback
    return TestClient(app)


def _enable_collector(mock_agent, stats=None):
    """为 mock agent 启用 feedback_collector。

    Args:
        mock_agent: 模拟的 AgentRuntime
        stats: get_stats 的返回值，默认为空统计

    Returns:
        mock_collector: 可用于进一步配置的模拟 collector
    """
    mock_collector = MagicMock()
    mock_collector.get_stats = AsyncMock(
        return_value=stats or {
            "total_feedback": 0,
            "average_score": 0.0,
            "thumbs_up": 0,
            "thumbs_down": 0,
        }
    )
    mock_collector.query_feedback = AsyncMock(return_value=[])
    mock_collector.store = MagicMock()
    mock_agent.feedback_collector = mock_collector
    return mock_collector


# ═══════════════════════════════════════════════════════════════════════
# 反馈提交端点测试
# ═══════════════════════════════════════════════════════════════════════


class TestFeedbackSubmit:
    """POST /agent/feedback 反馈提交端点测试。"""

    # ── 正常提交场景 ──

    def test_submit_thumbs_up_score_1(self, client_feedback, mock_agent_feedback):
        """thumbs 评分类型 + score=1 提交成功，返回 200。

        点赞反馈（score=1 表示用户认可回答）。
        """
        _enable_collector(mock_agent_feedback)
        mock_agent_feedback.rate_response = AsyncMock(return_value={
            "id": "fb-thumbs-up",
            "message_id": "msg-001",
            "rating": {"score": 1.0, "rating_type": "thumbs"},
            "status": "pending",
        })

        response = client_feedback.post("/agent/feedback", json={
            "message_id": "msg-001",
            "rating_type": "thumbs",
            "score": 1,
        })

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == "fb-thumbs-up"
        assert data["status"] == "pending"

    def test_submit_thumbs_down_score_0(self, client_feedback, mock_agent_feedback):
        """thumbs 评分类型 + score=0 提交成功，返回 200。

        点踩反馈（score=0 表示用户不认可回答）。
        """
        _enable_collector(mock_agent_feedback)
        mock_agent_feedback.rate_response = AsyncMock(return_value={
            "id": "fb-thumbs-down",
            "message_id": "msg-002",
            "rating": {"score": 0.0, "rating_type": "thumbs"},
            "status": "pending",
        })

        response = client_feedback.post("/agent/feedback", json={
            "message_id": "msg-002",
            "rating_type": "thumbs",
            "score": 0,
        })

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == "fb-thumbs-down"

    def test_submit_stars_score_3(self, client_feedback, mock_agent_feedback):
        """stars 评分类型 + score=3 提交成功，返回 200。

        三星评分反馈。
        """
        _enable_collector(mock_agent_feedback)
        mock_agent_feedback.rate_response = AsyncMock(return_value={
            "id": "fb-stars-3",
            "message_id": "msg-003",
            "rating": {"score": 3.0, "rating_type": "stars"},
            "status": "pending",
        })

        response = client_feedback.post("/agent/feedback", json={
            "message_id": "msg-003",
            "rating_type": "stars",
            "score": 3,
        })

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == "fb-stars-3"

    def test_submit_with_comment(self, client_feedback, mock_agent_feedback):
        """提交反馈时附带 comment 文本评论，请求成功。

        验证 comment 字段被正确传递。
        """
        _enable_collector(mock_agent_feedback)
        mock_agent_feedback.rate_response = AsyncMock(return_value={
            "id": "fb-comment",
            "message_id": "msg-004",
            "rating": {"score": 4.0, "rating_type": "stars"},
            "status": "pending",
        })

        response = client_feedback.post("/agent/feedback", json={
            "message_id": "msg-004",
            "rating_type": "stars",
            "score": 4,
            "comment": "回答很详细，但速度可以再快一些",
        })

        assert response.status_code == 200
        # 验证 rate_response 被调用时包含了 comment 参数
        call_kwargs = mock_agent_feedback.rate_response.call_args.kwargs
        assert call_kwargs["comment"] == "回答很详细，但速度可以再快一些"

    # ── 参数校验场景 ──

    def test_submit_missing_message_id_returns_422(self, client_feedback):
        """缺少必填字段 message_id 返回 422 验证错误。

        FeedbackRequest 中 message_id 为必填字段（Field(...)），
        FastAPI 自动执行请求体验证，验证失败不会进入路由处理函数。
        """
        response = client_feedback.post("/agent/feedback", json={
            "rating_type": "thumbs",
            "score": 1,
        })
        assert response.status_code == 422

    def test_submit_stars_score_out_of_range_returns_422(
        self, client_feedback, mock_agent_feedback
    ):
        """stars 类型 score 超出 1-5 范围时返回 422 验证错误。

        注意：当前 FeedbackRequest 模型中 score 字段未设置 ge/le 约束
        （如 Field(ge=1.0, le=5.0)），此用例需要先在 Schema 中添加约束后
        方能通过。目前实际返回 200（请求被路由处理器接受）。
        """
        _enable_collector(mock_agent_feedback)
        mock_agent_feedback.rate_response = AsyncMock(return_value={
            "id": "fb-out",
            "message_id": "msg-005",
            "rating": {"score": 10.0, "rating_type": "stars"},
            "status": "pending",
        })
        response = client_feedback.post("/agent/feedback", json={
            "message_id": "msg-005",
            "rating_type": "stars",
            "score": 10,
        })
        assert response.status_code == 422

    def test_submit_pairwise_missing_preferred_index_returns_422(
        self, client_feedback, mock_agent_feedback
    ):
        """pairwise 类型未传 preferred_index 返回 422 验证错误。

        pairwise 成对比较模式中 preferred_index 用于标记用户偏好项。
        当前 FeedbackRequest 中 preferred_index 为可选字段，
        需要在 Schema 中添加必填校验逻辑后方可通过此测试。
        """
        _enable_collector(mock_agent_feedback)
        mock_agent_feedback.rate_response = AsyncMock(return_value={
            "id": "fb-pw",
            "message_id": "msg-006",
            "rating": {"score": None, "rating_type": "pairwise"},
            "status": "pending",
        })
        response = client_feedback.post("/agent/feedback", json={
            "message_id": "msg-006",
            "rating_type": "pairwise",
        })
        assert response.status_code == 422

    def test_submit_invalid_rating_type_returns_422(
        self, client_feedback, mock_agent_feedback
    ):
        """无效的 rating_type 值返回 422 验证错误。

        rating_type 应为 thumbs/stars/pairwise 三者之一。
        当前 FeedbackRequest 中 rating_type 为普通字符串类型，
        需要改用 Literal["thumbs", "stars", "pairwise"] 约束后方可通过此测试。
        """
        _enable_collector(mock_agent_feedback)
        mock_agent_feedback.rate_response = AsyncMock(return_value={
            "id": "fb-inv",
            "message_id": "msg-007",
            "rating": {"score": 3.0, "rating_type": "invalid_type"},
            "status": "pending",
        })
        response = client_feedback.post("/agent/feedback", json={
            "message_id": "msg-007",
            "rating_type": "invalid_type",
            "score": 3,
        })
        assert response.status_code == 422

    def test_submit_empty_request_body_returns_422(self, client_feedback):
        """空请求体（无任何字段）返回 422 验证错误。

        message_id 为必填字段，空请求体会被 Pydantic 拦截。
        """
        response = client_feedback.post("/agent/feedback", json={})
        assert response.status_code == 422

    # ── 服务未就绪场景 ──

    def test_submit_without_collector_returns_501(self, client_feedback):
        """feedback_collector 未初始化时返回 501。

        即使请求参数全部正确，RLHF 功能被禁用时也应返回 501。
        """
        response = client_feedback.post("/agent/feedback", json={
            "message_id": "msg-008",
            "rating_type": "thumbs",
            "score": 1,
        })
        assert response.status_code == 501
        assert "disabled" in response.json()["detail"].lower()


# ═══════════════════════════════════════════════════════════════════════
# 反馈列表查询端点测试
# ═══════════════════════════════════════════════════════════════════════


class TestFeedbackList:
    """GET /agent/feedback/list 反馈列表查询端点测试。"""

    def test_list_empty_returns_200_with_empty_items(self, client_feedback, mock_agent_feedback):
        """无反馈数据时返回 200，items 为空列表，count 为 0。"""
        _enable_collector(mock_agent_feedback)

        response = client_feedback.get("/agent/feedback/list")

        assert response.status_code == 200
        data = response.json()
        assert data == {"items": [], "count": 0}

    def test_list_filter_by_session_id(self, client_feedback, mock_agent_feedback):
        """按 session_id 筛选反馈记录。

        模拟 query_feedback 返回匹配的记录，
        验证 session_id 参数被正确传递给底层查询方法。
        """
        mock_collector = _enable_collector(mock_agent_feedback)
        mock_fb = _make_mock_feedback("fb-001", "msg-001", 4.0, "stars")
        mock_collector.query_feedback = AsyncMock(return_value=[mock_fb])

        response = client_feedback.get("/agent/feedback/list", params={
            "session_id": "sess-abc",
        })

        assert response.status_code == 200
        data = response.json()
        assert data["count"] == 1
        assert len(data["items"]) == 1
        assert data["items"][0]["id"] == "fb-001"

        # 验证底层查询方法被正确调用
        mock_collector.query_feedback.assert_called_once_with(
            session_id="sess-abc",
            status=None,
            limit=100,
            offset=0,
        )

    def test_list_filter_by_status(self, client_feedback, mock_agent_feedback):
        """按 status 筛选反馈记录（如 pending、reviewed）。"""
        mock_collector = _enable_collector(mock_agent_feedback)
        mock_fb = _make_mock_feedback("fb-002", "msg-002", 5.0, "stars", status="reviewed")
        mock_collector.query_feedback = AsyncMock(return_value=[mock_fb])

        response = client_feedback.get("/agent/feedback/list", params={
            "status": "reviewed",
        })

        assert response.status_code == 200
        data = response.json()
        assert data["count"] == 1

        mock_collector.query_feedback.assert_called_once_with(
            session_id=None,
            status="reviewed",
            limit=100,
            offset=0,
        )

    def test_list_pagination_limit_offset(self, client_feedback, mock_agent_feedback):
        """分页参数 limit 和 offset 被正确传递。

        验证分页偏移和数量限制参数正确传递到底层查询方法。
        """
        mock_collector = _enable_collector(mock_agent_feedback)
        mock_collector.query_feedback = AsyncMock(return_value=[])

        response = client_feedback.get("/agent/feedback/list", params={
            "limit": 20,
            "offset": 40,
        })

        assert response.status_code == 200

        mock_collector.query_feedback.assert_called_once_with(
            session_id=None,
            status=None,
            limit=20,
            offset=40,
        )

    def test_list_default_params(self, client_feedback, mock_agent_feedback):
        """不传任何查询参数时使用默认值 limit=100, offset=0。"""
        mock_collector = _enable_collector(mock_agent_feedback)
        mock_collector.query_feedback = AsyncMock(return_value=[])

        response = client_feedback.get("/agent/feedback/list")

        assert response.status_code == 200

        mock_collector.query_feedback.assert_called_once_with(
            session_id=None,
            status=None,
            limit=100,
            offset=0,
        )

    def test_list_with_multiple_items(self, client_feedback, mock_agent_feedback):
        """有多条反馈时返回完整列表和正确的计数值。"""
        mock_collector = _enable_collector(mock_agent_feedback)
        fb1 = _make_mock_feedback("fb-001", "msg-001", 5.0, "stars")
        fb2 = _make_mock_feedback("fb-002", "msg-002", 3.0, "stars")
        fb3 = _make_mock_feedback("fb-003", "msg-003", 1.0, "thumbs")
        mock_collector.query_feedback = AsyncMock(return_value=[fb1, fb2, fb3])

        response = client_feedback.get("/agent/feedback/list")

        assert response.status_code == 200
        data = response.json()
        assert data["count"] == 3
        assert len(data["items"]) == 3
        assert data["items"][0]["id"] == "fb-001"
        assert data["items"][2]["id"] == "fb-003"

    def test_list_without_collector_returns_501(self, client_feedback):
        """feedback_collector 未初始化时列表查询返回 501。"""
        response = client_feedback.get("/agent/feedback/list")
        assert response.status_code == 501
        assert "disabled" in response.json()["detail"].lower()


# ═══════════════════════════════════════════════════════════════════════
# 反馈统计端点测试
# ═══════════════════════════════════════════════════════════════════════


class TestFeedbackStats:
    """GET /agent/feedback/stats 反馈统计端点测试。"""

    def test_stats_returns_normal_data(self, client_feedback, mock_agent_feedback):
        """正常返回统计数据，包含 total_feedback 和 average_score 等字段。"""
        _enable_collector(mock_agent_feedback, stats={
            "total_feedback": 42,
            "average_score": 4.1,
            "score_distribution": {"1": 2, "2": 3, "3": 8, "4": 12, "5": 17},
            "thumbs_up": 30,
            "thumbs_down": 5,
            "pending_review": 7,
            "sessions_with_feedback": 15,
        })

        response = client_feedback.get("/agent/feedback/stats")

        assert response.status_code == 200
        data = response.json()
        assert data["total_feedback"] == 42
        assert data["average_score"] == 4.1
        assert data["thumbs_up"] == 30
        assert data["thumbs_down"] == 5

    def test_stats_empty_data(self, client_feedback, mock_agent_feedback):
        """无反馈数据时返回空统计（所有计数为 0）。"""
        _enable_collector(mock_agent_feedback, stats={
            "total_feedback": 0,
            "average_score": 0.0,
            "score_distribution": {"1": 0, "2": 0, "3": 0, "4": 0, "5": 0},
            "thumbs_up": 0,
            "thumbs_down": 0,
            "pending_review": 0,
            "sessions_with_feedback": 0,
        })

        response = client_feedback.get("/agent/feedback/stats")

        assert response.status_code == 200
        data = response.json()
        assert data["total_feedback"] == 0
        assert data["average_score"] == 0.0

    def test_stats_without_collector_returns_501(self, client_feedback):
        """feedback_collector 未初始化时统计查询返回 501。"""
        response = client_feedback.get("/agent/feedback/stats")
        assert response.status_code == 501
        assert "disabled" in response.json()["detail"].lower()