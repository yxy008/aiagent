"""TDD 测试 - Pydantic 数据模型校验。

覆盖 spec 中定义的 API 契约：请求/响应模型的数据校验规则。
关联 spec: S002(ReAct循环), S003(多Agent协作), S004(MCP协议), S005(可插拔基础设施)
关联文档: doc/api_interaction.md

测试策略：
- 正向用例：合法数据应通过校验
- 边界用例：字段长度/范围边界值
- 负向用例：非法数据应抛出 ValidationError
"""

import pytest
from pydantic import ValidationError

from src.api.schemas import (
    ASRRequest,
    ChatRequest,
    ChatResponse,
    ErrorDetail,
    FeedbackRequest,
    FeedbackResponse,
    HealthResponse,
    MultimodalChatRequest,
    PreferenceExportRequest,
    SessionDetailResponse,
    SessionListResponse,
    SessionSummary,
    TTSRequest,
    ToolCallDetail,
    ToolConfigItem,
    ToolConfigResponse,
    ToolConfigUpdateRequest,
    ToolConfigUpdateResponse,
    ToolInfo,
    ToolListResponse,
)


# ============================================================
# ChatRequest 测试
# ============================================================

class TestChatRequest:
    """ChatRequest 数据模型校验测试。

    契约（api_interaction.md 3.1）：
    - message: 必填，1-10000 字符
    - session_id: 可选，string|null
    - stream: 可选，默认 false
    - history: 可选，array|null
    - model: 可选，string|null
    - temperature: 可选，0.0-2.0
    """

    def test_valid_minimal_request(self):
        """正向：只提供必填字段 message。"""
        req = ChatRequest(message="你好")
        assert req.message == "你好"
        assert req.session_id is None
        assert req.stream is False
        assert req.history is None
        assert req.model is None
        assert req.temperature is None

    def test_valid_full_request(self):
        """正向：提供所有字段。"""
        req = ChatRequest(
            message="北京天气",
            session_id="abc123",
            stream=True,
            history=[{"role": "user", "content": "你好"}],
            model="gpt-4o",
            temperature=0.7,
        )
        assert req.message == "北京天气"
        assert req.session_id == "abc123"
        assert req.stream is True
        assert req.history is not None and len(req.history) == 1
        assert req.model == "gpt-4o"
        assert req.temperature == 0.7

    def test_message_empty_string_rejected(self):
        """负向：空字符串 message 应被拒绝。"""
        with pytest.raises(ValidationError):
            ChatRequest(message="")

    def test_message_too_long_rejected(self):
        """负向：超过 10000 字符的 message 应被拒绝。"""
        with pytest.raises(ValidationError):
            ChatRequest(message="x" * 10001)

    def test_message_max_length_accepted(self):
        """边界：10000 字符的 message 应通过。"""
        req = ChatRequest(message="x" * 10000)
        assert len(req.message) == 10000

    def test_message_single_char_accepted(self):
        """边界：1 字符的 message 应通过。"""
        req = ChatRequest(message="a")
        assert req.message == "a"

    def test_temperature_boundary_zero(self):
        """边界：temperature=0.0 应通过。"""
        req = ChatRequest(message="test", temperature=0.0)
        assert req.temperature == 0.0

    def test_temperature_boundary_two(self):
        """边界：temperature=2.0 应通过。"""
        req = ChatRequest(message="test", temperature=2.0)
        assert req.temperature == 2.0

    def test_temperature_below_zero_rejected(self):
        """负向：temperature < 0.0 应被拒绝。"""
        with pytest.raises(ValidationError):
            ChatRequest(message="test", temperature=-0.1)

    def test_temperature_above_two_rejected(self):
        """负向：temperature > 2.0 应被拒绝。"""
        with pytest.raises(ValidationError):
            ChatRequest(message="test", temperature=2.1)

    def test_missing_message_rejected(self):
        """负向：缺少 message 字段应被拒绝。"""
        with pytest.raises(ValidationError):
            ChatRequest()  # type: ignore[call-arg]


# ============================================================
# ChatResponse 测试
# ============================================================

class TestChatResponse:
    """ChatResponse 数据模型校验测试。

    契约（api_interaction.md 3.1）：
    - session_id: 必填
    - response: 必填
    - iterations: 必填
    - tool_calls: 默认空列表
    - tokens: 默认空字典
    - errors: 默认空列表
    """

    def test_valid_minimal_response(self):
        """正向：只提供必填字段。"""
        resp = ChatResponse(session_id="abc", response="回答", iterations=1)
        assert resp.session_id == "abc"
        assert resp.response == "回答"
        assert resp.iterations == 1
        assert resp.tool_calls == []
        assert resp.tokens == {}
        assert resp.errors == []

    def test_valid_full_response(self):
        """正向：提供所有字段。"""
        resp = ChatResponse(
            session_id="abc",
            response="回答",
            iterations=2,
            tool_calls=[ToolCallDetail(tool="weather", arguments={"city": "北京"})],
            tokens={"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150},
            errors=[],
            message_id="msg_123",
            system_prompt="You are helpful",
            rounds=[{"iteration": 1, "thought": "查询天气"}],
            messages_context=[{"role": "user", "content": "你好"}],
            final_prompt_type="normal_completion",
        )
        assert resp.message_id == "msg_123"
        assert len(resp.tool_calls) == 1
        assert resp.tokens["total_tokens"] == 150

    def test_missing_required_field_rejected(self):
        """负向：缺少必填字段应被拒绝。"""
        with pytest.raises(ValidationError):
            ChatResponse(session_id="abc")  # type: ignore[call-arg]


# ============================================================
# ToolCallDetail 测试
# ============================================================

class TestToolCallDetail:
    """ToolCallDetail 数据模型校验测试。"""

    def test_valid_tool_call(self):
        """正向：合法的工具调用详情。"""
        tc = ToolCallDetail(
            tool="weather",
            arguments={"city": "北京"},
            result_summary="北京 25C 晴",
            iteration=1,
            duration_ms=1200,
        )
        assert tc.tool == "weather"
        assert tc.arguments == {"city": "北京"}
        assert tc.result_summary == "北京 25C 晴"
        assert tc.error is None
        assert tc.iteration == 1
        assert tc.duration_ms == 1200

    def test_tool_call_with_error(self):
        """正向：带错误的工具调用详情。"""
        tc = ToolCallDetail(
            tool="weather",
            arguments={"city": "北京"},
            error="API timeout",
            iteration=1,
        )
        assert tc.error == "API timeout"
        assert tc.result_summary is None


# ============================================================
# Session 相关模型测试
# ============================================================

class TestSessionModels:
    """会话管理相关模型校验测试。

    契约（api_interaction.md 6.x）：
    """

    def test_session_summary(self):
        """正向：合法的 SessionSummary。"""
        s = SessionSummary(
            session_id="abc123",
            created_at="2026-06-01T10:00:00",
            status="active",
            message_count=5,
            title="测试会话",
        )
        assert s.session_id == "abc123"
        assert s.message_count == 5

    def test_session_list_response(self):
        """正向：合法的 SessionListResponse。"""
        resp = SessionListResponse(sessions=[
            SessionSummary(
                session_id="abc",
                created_at="2026-06-01T10:00:00",
                status="active",
                message_count=1,
            ),
        ])
        assert len(resp.sessions) == 1

    def test_session_detail_response(self):
        """正向：合法的 SessionDetailResponse。"""
        resp = SessionDetailResponse(
            session_id="abc",
            created_at="2026-06-01T10:00:00",
            updated_at="2026-06-01T10:05:00",
            status="active",
            messages=[{"role": "user", "content": "你好"}],
            metrics={"total_tokens": 100},
        )
        assert resp.session_id == "abc"
        assert len(resp.messages) == 1


# ============================================================
# Tool 相关模型测试
# ============================================================

class TestToolModels:
    """工具管理相关模型校验测试。

    契约（api_interaction.md 5.x）：
    """

    def test_tool_info(self):
        """正向：合法的 ToolInfo。"""
        info = ToolInfo(
            name="weather",
            description="查询天气",
            parameters={"type": "object", "properties": {"city": {"type": "string"}}},
            category="life",
            display_name="天气查询",
            description_zh="查询天气信息",
            category_zh="生活服务",
        )
        assert info.name == "weather"
        assert info.category == "life"

    def test_tool_list_response(self):
        """正向：合法的 ToolListResponse。"""
        resp = ToolListResponse(tools=[
            ToolInfo(name="weather", description="天气", parameters={}, category="life"),
        ])
        assert len(resp.tools) == 1

    def test_tool_config_item(self):
        """正向：合法的 ToolConfigItem。"""
        item = ToolConfigItem(name="weather", enabled=True, available=True)
        assert item.enabled is True
        assert item.available is True

    def test_tool_config_update_request(self):
        """正向：合法的 ToolConfigUpdateRequest。"""
        req = ToolConfigUpdateRequest(tools={"weather": True, "browser": False})
        assert req.tools["weather"] is True
        assert req.tools["browser"] is False

    def test_tool_config_update_response(self):
        """正向：合法的 ToolConfigUpdateResponse。"""
        resp = ToolConfigUpdateResponse(success=True, updated=["weather"])
        assert resp.success is True
        assert "weather" in resp.updated


# ============================================================
# HealthResponse 测试
# ============================================================

class TestHealthResponse:
    """健康检查响应模型校验测试。

    契约（api_interaction.md 10.x）：
    """

    def test_valid_health_response(self):
        """正向：合法的健康检查响应。"""
        resp = HealthResponse(
            model="gpt-4o-mini",
            provider="openai",
            tools=20,
        )
        assert resp.status == "ok"
        assert resp.model == "gpt-4o-mini"
        assert resp.provider == "openai"
        assert resp.tools == 20
        assert resp.version == "2.0.0"


# ============================================================
# ErrorDetail 测试
# ============================================================

class TestErrorDetail:
    """错误详情模型校验测试。

    契约（api_interaction.md 2.2）：
    """

    def test_valid_error_detail(self):
        """正向：合法的错误详情。"""
        err = ErrorDetail(
            error="参数校验失败",
            detail="message 字段不能为空",
            code="VALIDATION_ERROR",
        )
        assert err.error == "参数校验失败"
        assert err.code == "VALIDATION_ERROR"

    def test_error_detail_without_optional(self):
        """正向：只提供必填字段。"""
        err = ErrorDetail(error="内部错误")
        assert err.detail is None
        assert err.code is None


# ============================================================
# Multimodal 相关模型测试
# ============================================================

class TestMultimodalModels:
    """多模态相关模型校验测试。

    契约（api_interaction.md 9.x）：
    """

    def test_multimodal_chat_request(self):
        """正向：合法的多模态对话请求。"""
        req = MultimodalChatRequest(
            text="这张图片里有什么？",
            images=["https://example.com/photo.jpg"],
            session_id="abc",
        )
        assert req.text == "这张图片里有什么？"
        assert req.images is not None and len(req.images) == 1

    def test_multimodal_chat_request_text_only(self):
        """正向：纯文本多模态请求（无图片）。"""
        req = MultimodalChatRequest(text="你好")
        assert req.images is None

    def test_tts_request(self):
        """正向：合法的 TTS 请求。"""
        req = TTSRequest(text="你好世界", voice="nova", speed=1.0)
        assert req.text == "你好世界"
        assert req.voice == "nova"
        assert req.speed == 1.0

    def test_tts_text_too_long_rejected(self):
        """负向：超过 4096 字符的 TTS 文本应被拒绝。"""
        with pytest.raises(ValidationError):
            TTSRequest(text="x" * 4097)

    def test_tts_text_empty_rejected(self):
        """负向：空字符串 TTS 文本应被拒绝。"""
        with pytest.raises(ValidationError):
            TTSRequest(text="")

    def test_tts_speed_below_min_rejected(self):
        """负向：speed < 0.25 应被拒绝。"""
        with pytest.raises(ValidationError):
            TTSRequest(text="test", speed=0.24)

    def test_tts_speed_above_max_rejected(self):
        """负向：speed > 4.0 应被拒绝。"""
        with pytest.raises(ValidationError):
            TTSRequest(text="test", speed=4.1)

    def test_asr_request(self):
        """正向：合法的 ASR 请求。"""
        req = ASRRequest(file_path="/tmp/recording.wav", language="zh")
        assert req.file_path == "/tmp/recording.wav"
        assert req.language == "zh"

    def test_asr_request_auto_detect(self):
        """正向：ASR 请求不指定语言（自动检测）。"""
        req = ASRRequest(file_path="/tmp/recording.wav")
        assert req.language is None


# ============================================================
# RLHF Feedback 相关模型测试
# ============================================================

class TestFeedbackModels:
    """RLHF 反馈相关模型校验测试。

    契约（api_interaction.md 7.x）：
    """

    def test_feedback_request_thumbs(self):
        """正向：点赞类型反馈。"""
        req = FeedbackRequest(message_id="msg_123", rating_type="thumbs", score=1.0)
        assert req.rating_type == "thumbs"
        assert req.score == 1.0

    def test_feedback_request_stars(self):
        """正向：星级评分类型反馈。"""
        req = FeedbackRequest(message_id="msg_123", rating_type="stars", score=4.0)
        assert req.rating_type == "stars"

    def test_feedback_request_pairwise(self):
        """正向：配对比较类型反馈。"""
        req = FeedbackRequest(
            message_id="msg_123",
            rating_type="pairwise",
            preferred_index=1,
        )
        assert req.preferred_index == 1

    def test_feedback_response(self):
        """正向：合法的反馈响应。"""
        resp = FeedbackResponse(
            id="fb_xyz789",
            message_id="msg_abc123",
            rating={"type": "thumbs", "score": 1},
            status="recorded",
        )
        assert resp.status == "recorded"

    def test_preference_export_request(self):
        """正向：合法的偏好导出请求。"""
        req = PreferenceExportRequest(format="all", output_dir="data/", min_score_delta=1.0, limit=1000)
        assert req.format == "all"
        assert req.limit == 1000

    def test_preference_export_request_defaults(self):
        """正向：偏好导出请求使用默认值。"""
        req = PreferenceExportRequest()
        assert req.format == "all"
        assert req.output_dir == "data/"
        assert req.min_score_delta == 1.0
        assert req.limit == 1000
