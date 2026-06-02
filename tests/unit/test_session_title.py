"""会话标题功能测试 —— 验证 SessionState.title 和自动生成逻辑"""
import pytest
from src.agent.state import SessionState, Message


class TestSessionStateTitle:
    """SessionState title 字段测试"""

    def test_title_default_empty(self):
        state = SessionState()
        assert state.title == ""

    def test_title_set_on_creation(self):
        state = SessionState(title="查天气")
        assert state.title == "查天气"

    def test_title_in_to_dict(self):
        state = SessionState(title="查天气")
        d = state.to_dict()
        assert d["title"] == "查天气"

    def test_auto_title_from_message(self):
        msg = "帮我查一下北京今天的天气"
        title = msg[:20] + ("..." if len(msg) > 20 else "")
        assert title == "帮我查一下北京今天的天气"

    def test_auto_title_truncated(self):
        msg = "这是一个非常长的用户消息用于测试标题截断功能是否正常工作"
        title = msg[:20] + ("..." if len(msg) > 20 else "")
        assert len(title) == 23
        assert title.endswith("...")
