"""前后端 API 对齐测试 —— 验证 Schema 字段与前端期望一致"""
import pytest
import uuid
from src.api.schemas import (
    ChatRequest,
    ChatResponse,
    ToolCallDetail,
    ToolInfo,
    SessionSummary,
    HealthResponse,
)


class TestChatRequestAlignment:
    """ChatRequest 字段对齐测试"""

    def test_has_stream_field(self):
        req = ChatRequest(message="hello", stream=False)
        assert req.stream is False

    def test_has_model_field(self):
        req = ChatRequest(message="hello", model="gpt-4o")
        assert req.model == "gpt-4o"

    def test_has_temperature_field(self):
        req = ChatRequest(message="hello", temperature=0.7)
        assert req.temperature == 0.7

    def test_optional_fields_default_none(self):
        req = ChatRequest(message="hello")
        assert req.stream is False
        assert req.session_id is None
        assert req.model is None
        assert req.temperature is None
        assert req.history is None


class TestChatResponseAlignment:
    """ChatResponse 字段对齐测试"""

    def test_has_message_id(self):
        resp = ChatResponse(
            session_id="s1",
            message_id=str(uuid.uuid4()),
            response="hi",
            iterations=1,
        )
        assert resp.message_id != ""

    def test_message_id_default_empty(self):
        resp = ChatResponse(
            session_id="s1",
            response="hi",
            iterations=1,
        )
        assert resp.message_id == ""

    def test_errors_is_dict_list(self):
        resp = ChatResponse(
            session_id="s1",
            response="",
            iterations=0,
            errors=[{"error": "timeout", "detail": "LLM timed out"}],
        )
        assert isinstance(resp.errors, list)
        assert isinstance(resp.errors[0], dict)

    def test_tool_calls_no_result_field(self):
        tc = ToolCallDetail(tool="calculator", arguments={"expr": "1+1"})
        assert not hasattr(tc, "result") or getattr(tc, "result", None) is None


class TestSessionSummaryAlignment:
    """SessionSummary 字段对齐测试"""

    def test_has_title_field(self):
        s = SessionSummary(
            session_id="s1",
            created_at="2026-01-01",
            status="active",
            message_count=5,
            title="查天气",
        )
        assert s.title == "查天气"

    def test_title_default_empty(self):
        s = SessionSummary(
            session_id="s1",
            created_at="2026-01-01",
            status="active",
            message_count=0,
        )
        assert s.title == ""


class TestToolInfoAlignment:
    """ToolInfo 字段对齐测试"""

    def test_has_i18n_fields(self):
        info = ToolInfo(
            name="calculator",
            description="math",
            parameters={},
            category="compute",
            display_name="数学计算器",
            description_zh="数学运算",
            category_zh="计算",
        )
        assert info.display_name == "数学计算器"

    def test_no_enabled_field(self):
        info = ToolInfo(
            name="calculator",
            description="math",
            parameters={},
            category="compute",
        )
        assert not hasattr(info, "enabled")


class TestHealthResponseAlignment:
    """HealthResponse 字段对齐测试"""

    def test_version_is_2_0_0(self):
        h = HealthResponse(
            status="ok",
            model="gpt-4o",
            provider="openai",
            tools=10,
        )
        assert h.version == "2.0.0"

    def test_has_provider_field(self):
        h = HealthResponse(
            status="ok",
            model="gpt-4o",
            provider="openai",
            tools=10,
        )
        assert h.provider == "openai"
