"""多模态功能测试用例。

TDD Red 阶段：先编写测试用例，实现后全部通过。

测试覆盖：
1. 图片上传端点
2. 图片格式/大小校验
3. ASR 文件上传端点
4. chat_multimodal 正确传入图片
5. chat_multimodal 无图片回退
"""

import base64
import io
import os
import sys
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))


@pytest.mark.asyncio
async def test_image_upload():
    """测试上传图片返回 base64 URL。"""
    from src.api.routes.multimodal import upload_image

    png_header = b'\x89PNG\r\n\x1a\n'
    fake_png = png_header + b'\x00' * 100

    mock_file = MagicMock()
    mock_file.filename = "test.png"
    mock_file.content_type = "image/png"
    mock_file.read = AsyncMock(return_value=fake_png)
    mock_file.size = len(fake_png)

    result = await upload_image(mock_file)
    assert result["filename"] == "test.png"
    assert result["url"].startswith("data:image/png;base64,")
    assert result["size"] == len(fake_png)


@pytest.mark.asyncio
async def test_image_upload_invalid_format():
    """测试上传不支持的格式返回错误。"""
    from src.api.routes.multimodal import upload_image
    from fastapi import HTTPException

    mock_file = MagicMock()
    mock_file.filename = "test.txt"
    mock_file.content_type = "text/plain"
    mock_file.read = AsyncMock(return_value=b"hello")

    with pytest.raises(HTTPException) as exc_info:
        await upload_image(mock_file)
    assert exc_info.value.status_code == 400


@pytest.mark.asyncio
async def test_image_upload_too_large():
    """测试上传超大文件返回错误。"""
    from src.api.routes.multimodal import upload_image, MAX_IMAGE_SIZE
    from fastapi import HTTPException

    mock_file = MagicMock()
    mock_file.filename = "big.png"
    mock_file.content_type = "image/png"
    mock_file.read = AsyncMock(return_value=b'\x89PNG' + b'\x00' * (MAX_IMAGE_SIZE + 1))
    mock_file.size = MAX_IMAGE_SIZE + 5

    with pytest.raises(HTTPException) as exc_info:
        await upload_image(mock_file)
    assert exc_info.value.status_code == 400


@pytest.mark.asyncio
async def test_asr_upload():
    """测试上传音频文件返回转录文本。"""
    from src.api.routes.multimodal import transcribe_upload

    mock_file = MagicMock()
    mock_file.filename = "test.webm"
    mock_file.content_type = "audio/webm"
    mock_file.read = AsyncMock(return_value=b'\x00' * 100)

    with patch("src.multimodal.audio_handler.speech_to_text", new_callable=AsyncMock, return_value="你好世界"):
        result = await transcribe_upload(mock_file, language=None)

    assert result["text"] == "你好世界"


@pytest.mark.asyncio
async def test_chat_multimodal_with_images():
    """测试多模态对话正确传入图片。"""
    from src.multimodal.content_builder import build_chat_messages

    messages = build_chat_messages(
        user_message="描述这张图片",
        images=["data:image/png;base64,iVBOR..."],
        provider="openai",
    )

    assert len(messages) >= 1
    user_msg = messages[-1]
    assert user_msg["role"] == "user"
    content = user_msg["content"]
    assert isinstance(content, list)
    has_image = any(item.get("type") == "image_url" for item in content)
    assert has_image


@pytest.mark.asyncio
async def test_chat_multimodal_without_images():
    """测试无图片时回退到纯文本。"""
    from src.multimodal.content_builder import build_chat_messages

    messages = build_chat_messages(
        user_message="你好",
        images=None,
        provider="openai",
    )

    assert len(messages) >= 1
    user_msg = messages[-1]
    assert user_msg["role"] == "user"
    content = user_msg["content"]
    assert isinstance(content, str)
    assert content == "你好"


@pytest.mark.asyncio
async def test_image_upload_supported_formats():
    """测试支持的图片格式。"""
    from src.multimodal.image_handler import is_supported_format

    assert is_supported_format("image/png") is True
    assert is_supported_format("image/jpeg") is True
    assert is_supported_format("image/gif") is True
    assert is_supported_format("image/webp") is True
    assert is_supported_format("image/bmp") is False
    assert is_supported_format("text/plain") is False
