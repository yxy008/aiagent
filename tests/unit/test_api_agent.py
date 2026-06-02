"""Agent API 端点测试模块。

测试 /agent/chat、/agent/chat/stream、/agent/chat/multimodal、
/agent/audio/speak、/agent/audio/transcribe 端点。
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.routes.agent import router as agent_router
from src.api.routes.multimodal import router as multimodal_router


# =============================================================================
# Fixtures — 构建测试用的 FastAPI 应用和 Mock AgentRuntime
# =============================================================================


@pytest.fixture
def mock_agent_runtime():
    """创建 Mock AgentRuntime，模拟 Agent 的 chat / chat_multimodal 等核心方法。"""
    agent = MagicMock()
    agent.chat = AsyncMock(return_value={
        "session_id": "test-session-id",
        "response": "这是测试回复",
        "iterations": 2,
        "tool_calls": [],
        "tokens": {"total": 100},
        "errors": [],
    })
    agent.chat_with_history = AsyncMock(return_value={
        "session_id": "test-session-id-history",
        "response": "这是带历史的测试回复",
        "iterations": 1,
        "tool_calls": [],
        "tokens": {"total": 50},
        "errors": [],
    })
    agent.chat_multimodal = AsyncMock(return_value={
        "session_id": "test-multimodal-session",
        "response": "这是多模态测试回复",
        "iterations": 1,
        "tool_calls": [],
        "tokens": {"total": 80},
        "errors": [],
    })
    agent.session_store = MagicMock()
    return agent


@pytest.fixture
def test_app(mock_agent_runtime):
    """构建最小 FastAPI 测试应用，注册 agent 和 multimodal 路由，注入 Mock AgentRuntime。"""
    app = FastAPI()
    app.include_router(agent_router)
    app.include_router(multimodal_router)
    app.state.agent = mock_agent_runtime
    return app


@pytest.fixture
def client(test_app):
    """基于测试应用创建的 FastAPI TestClient。"""
    return TestClient(test_app)


# =============================================================================
# TestChatEndpoint — 测试 /agent/chat 端点
# =============================================================================


class TestChatEndpoint:
    """测试非流式对话端点 POST /agent/chat。"""

    def test_empty_message_returns_422(self, client):
        """空消息（空字符串）应返回 422 校验错误。"""
        response = client.post("/agent/chat", json={"message": ""})
        assert response.status_code == 422

    def test_message_too_long_returns_422(self, client):
        """超长消息（超过 10000 字符）应返回 422 校验错误。"""
        long_message = "x" * 10001
        response = client.post("/agent/chat", json={"message": long_message})
        assert response.status_code == 422

    def test_missing_message_field_returns_422(self, client):
        """请求体中缺少 message 字段应返回 422 校验错误。"""
        response = client.post("/agent/chat", json={})
        assert response.status_code == 422

    def test_temperature_out_of_range_returns_422(self, client):
        """temperature 超出范围（>2.0）应返回 422 校验错误。"""
        response = client.post("/agent/chat", json={
            "message": "测试消息",
            "temperature": 3.0,
        })
        assert response.status_code == 422

    def test_temperature_below_zero_returns_422(self, client):
        """temperature 低于 0 应返回 422 校验错误。"""
        response = client.post("/agent/chat", json={
            "message": "测试消息",
            "temperature": -1.0,
        })
        assert response.status_code == 422

    def test_stream_true_returns_400(self, client):
        """stream=True 时应返回 400 错误，提示使用 /agent/chat/stream 端点。"""
        response = client.post("/agent/chat", json={
            "message": "测试消息",
            "stream": True,
        })
        assert response.status_code == 400
        assert "stream" in response.json()["detail"].lower()

    def test_normal_message_returns_200(self, client, mock_agent_runtime):
        """正常消息应返回 200，包含 session_id 和 response 字段。"""
        response = client.post("/agent/chat", json={
            "message": "你好，请帮我计算一下",
        })
        assert response.status_code == 200
        data = response.json()
        assert data["session_id"] == "test-session-id"
        assert data["response"] == "这是测试回复"
        assert data["iterations"] == 2
        mock_agent_runtime.chat.assert_awaited_once()

    def test_message_with_history_calls_chat_with_history(self, client, mock_agent_runtime):
        """带 history 的请求应调用 chat_with_history 方法。"""
        response = client.post("/agent/chat", json={
            "message": "继续刚才的话题",
            "history": [
                {"role": "user", "content": "之前的问题"},
                {"role": "assistant", "content": "之前的回答"},
            ],
        })
        assert response.status_code == 200
        mock_agent_runtime.chat_with_history.assert_awaited_once()
        mock_agent_runtime.chat.assert_not_awaited()

    def test_message_with_session_id(self, client, mock_agent_runtime):
        """带 session_id 的请求应将 session_id 传递给 chat 方法。"""
        response = client.post("/agent/chat", json={
            "message": "继续对话",
            "session_id": "existing-session",
        })
        assert response.status_code == 200
        mock_agent_runtime.chat.assert_awaited_once_with(
            "继续对话", session_id="existing-session"
        )


# =============================================================================
# TestStreamEndpoint — 测试 /agent/chat/stream 端点
# =============================================================================


class TestStreamEndpoint:
    """测试流式对话端点 POST /agent/chat/stream。"""

    def test_stream_endpoint_returns_200(self, client):
        """流式端点正常请求应返回 200，Content-Type 应为 text/event-stream。"""
        # 需要 mock StreamEmitter 的 stream_agent_response 方法
        async def mock_stream():
            yield {"event": "start", "data": '{"session_id": "test"}'}
            yield {"event": "done", "data": '{"response": "流式回复"}'}

        with patch("src.api.routes.agent.StreamEmitter") as MockEmitter:
            mock_emitter = MagicMock()
            mock_emitter.stream_agent_response.return_value = mock_stream()
            MockEmitter.return_value = mock_emitter

            response = client.post("/agent/chat/stream", json={
                "message": "流式消息",
            })
            assert response.status_code == 200
            assert "text/event-stream" in response.headers.get("content-type", "")

    def test_stream_with_empty_message_returns_422(self, client):
        """流式端点空消息应返回 422。"""
        response = client.post("/agent/chat/stream", json={"message": ""})
        assert response.status_code == 422


# =============================================================================
# TestMultimodalEndpoint — 测试 /agent/chat/multimodal 端点
# =============================================================================


class TestMultimodalEndpoint:
    """测试多模态对话端点 POST /agent/chat/multimodal。"""

    def test_multimodal_without_text_returns_200(self, client, mock_agent_runtime):
        """MultimodalChatRequest 中 text 字段有默认值 ""，不传 text 时使用默认值。
        只传 images 不含 text 也是合法的请求，应返回 200。"""
        response = client.post("/agent/chat/multimodal", json={
            "images": ["https://example.com/image.png"],
        })
        assert response.status_code == 200
        mock_agent_runtime.chat_multimodal.assert_awaited_once()

    def test_normal_text_and_images_returns_200(self, client, mock_agent_runtime):
        """正常 text + images 请求应返回 200。"""
        response = client.post("/agent/chat/multimodal", json={
            "text": "请描述这张图片",
            "images": ["https://example.com/photo.jpg"],
        })
        assert response.status_code == 200
        data = response.json()
        assert data["session_id"] == "test-multimodal-session"
        assert data["response"] == "这是多模态测试回复"
        mock_agent_runtime.chat_multimodal.assert_awaited_once()

    def test_multimodal_with_session_id(self, client, mock_agent_runtime):
        """带 session_id 的多模态请求应正确传递参数。"""
        response = client.post("/agent/chat/multimodal", json={
            "text": "继续分析图片",
            "images": ["https://example.com/chart.png"],
            "session_id": "existing-multimodal-session",
        })
        assert response.status_code == 200
        mock_agent_runtime.chat_multimodal.assert_awaited_once_with(
            text="继续分析图片",
            images=["https://example.com/chart.png"],
            session_id="existing-multimodal-session",
        )


# =============================================================================
# TestAudioEndpoint — 测试 /agent/audio 端点
# =============================================================================


class TestAudioEndpoint:
    """测试音频端点：TTS /agent/audio/speak 和 ASR /agent/audio/transcribe。"""

    # ----- TTS 测试 -----

    def test_tts_missing_text_returns_422(self, client):
        """TTS 请求缺少 text 字段应返回 422。"""
        response = client.post("/agent/audio/speak", json={})
        assert response.status_code == 422

    def test_tts_empty_text_returns_422(self, client):
        """TTS 请求 text 为空字符串应返回 422（min_length=1）。"""
        response = client.post("/agent/audio/speak", json={"text": ""})
        assert response.status_code == 422

    def test_tts_normal_request_returns_200(self, client):
        """TTS 正常请求应返回 200，响应体为音频二进制数据。"""
        # 构造 mock 音频对象
        class MockAudioFormat:
            value = "mp3"

        class MockAudio:
            data = b"fake-audio-bytes"
            format = MockAudioFormat()

        with patch("src.multimodal.audio_handler.text_to_speech", new=AsyncMock(return_value=MockAudio())):
            response = client.post("/agent/audio/speak", json={
                "text": "你好世界",
                "voice": "nova",
                "speed": 1.0,
            })
            assert response.status_code == 200
            assert response.content == b"fake-audio-bytes"
            assert "audio/mp3" in response.headers.get("content-type", "")

    def test_tts_with_custom_speed(self, client):
        """TTS 请求带自定义语速应正常返回 200。"""
        class MockAudioFormat:
            value = "wav"

        class MockAudio:
            data = b"custom-speed-audio"
            format = MockAudioFormat()

        with patch("src.multimodal.audio_handler.text_to_speech", new=AsyncMock(return_value=MockAudio())):
            response = client.post("/agent/audio/speak", json={
                "text": "快速朗读",
                "voice": "alloy",
                "speed": 2.0,
            })
            assert response.status_code == 200
            assert response.content == b"custom-speed-audio"
            assert "audio/wav" in response.headers.get("content-type", "")

    def test_tts_speed_out_of_range_returns_422(self, client):
        """TTS speed 超出范围（>4.0）应返回 422。"""
        response = client.post("/agent/audio/speak", json={
            "text": "测试",
            "speed": 5.0,
        })
        assert response.status_code == 422

    # ----- ASR 测试 -----

    def test_asr_missing_file_path_returns_422(self, client):
        """ASR 请求缺少 file_path 字段应返回 422。"""
        response = client.post("/agent/audio/transcribe", json={})
        assert response.status_code == 422

    def test_asr_normal_request_returns_200(self, client):
        """ASR 正常请求应返回 200，包含转录文本。"""
        with patch("src.multimodal.audio_handler.transcribe_file", new=AsyncMock(return_value="这是转录的文本")):
            response = client.post("/agent/audio/transcribe", json={
                "file_path": "/tmp/test_audio.wav",
                "language": "zh",
            })
            assert response.status_code == 200
            data = response.json()
            assert data["text"] == "这是转录的文本"
            assert data["language"] == "zh"

    def test_asr_without_language_returns_auto(self, client):
        """ASR 不指定语言时应返回 language 为 'auto'。"""
        with patch("src.multimodal.audio_handler.transcribe_file", new=AsyncMock(return_value="auto detected text")):
            response = client.post("/agent/audio/transcribe", json={
                "file_path": "/tmp/test_audio.mp3",
            })
            assert response.status_code == 200
            data = response.json()
            assert data["text"] == "auto detected text"
            assert data["language"] == "auto"