"""multimodal.content_builder - 多模态内容构建器。

将内部的 MultimodalMessage 格式转换为不同 LLM 提供商
的 API 格式。本地支持 OpenAI Vision 和 Anthropic Claude Vision。

提供便捷函数用于快速构建：
- 单图片消息（quick_vision_message）
- 完整聊天消息列表（build_chat_messages）
- 提供商格式转换（build_openai_message / build_anthropic_message）
"""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any

from src.multimodal.types import (
    MultimodalMessage,
    TextContent,
    ImageContent,
    AudioContent,
    ImageDetail,
)

import structlog

logger = structlog.get_logger(__name__)


def build_user_message(
    text: str = "",
    images: list[str] | None = None,          # 图片 URL 列表或本地文件路径列表
    image_detail: ImageDetail = ImageDetail.AUTO,
) -> MultimodalMessage:
    """从文本和可选图片构建多模态用户消息。

    Args:
        text: 消息的文本部分。
        images: 图片 URL 或本地文件路径列表。
                - http(s):// 开头 → 作为 URL 传递
                - data: 开头 → 作为 data URL 传递
                - 其他 → 作为本地文件路径，自动转 base64
        image_detail: Vision API 的图片分辨率细节。

    Returns:
        构建好的 MultimodalMessage，可直接转换为提供商格式。
    """
    msg = MultimodalMessage(role="user")

    if text:
        msg.add_text(text)

    for img in (images or []):
        if img.startswith("http://") or img.startswith("https://") or img.startswith("data:"):
            # URL 或 data URL → 直接使用
            msg.add_image_url(img, detail=image_detail)
        else:
            # 本地文件路径 → 自动转 base64 data URL
            msg.add_image_file(img, detail=image_detail)

    return msg


def build_openai_message(
    msg: MultimodalMessage,
) -> dict[str, Any]:
    """将 MultimodalMessage 转换为 OpenAI Vision API 格式。

    智能优化：
    - 纯文本消息 → 简单格式: {"role": "user", "content": "text"}
    - 含图片消息 → 数组格式: {"role": "user", "content": [...]}

    Args:
        msg: 要转换的多模态消息。

    Returns:
        OpenAI Chat API 兼容的消息字典。
    """
    text_parts = [c for c in msg.content if isinstance(c, TextContent)]
    image_parts = [c for c in msg.content if isinstance(c, ImageContent)]

    if not image_parts:
        # 纯文本消息 —— 使用简单格式（content 为字符串）
        return {
            "role": msg.role,
            "content": " ".join(p.text for p in text_parts),
        }

    # 多模态消息 —— 使用数组格式（content 为对象数组）
    content_parts: list[dict[str, Any]] = []

    for text_part in text_parts:
        content_parts.append({"type": "text", "text": text_part.text})

    for img_part in image_parts:
        content_parts.append({
            "type": "image_url",
            "image_url": {
                "url": img_part.url,
                "detail": img_part.detail.value,
            },
        })

    return {"role": msg.role, "content": content_parts}


def build_anthropic_message(
    msg: MultimodalMessage,
) -> dict[str, Any]:
    """将 MultimodalMessage 转换为 Anthropic Claude Vision 格式。

    Claude 期望 content 为一个 content blocks 数组：
    - 文本块: {"type": "text", "text": "..."}
    - 图片块: {"type": "image", "source": {"type": "base64", "media_type": "...", "data": "..."}}

    Args:
        msg: 要转换的多模态消息。

    Returns:
        Anthropic Claude API 兼容的消息字典。
    """
    blocks: list[dict[str, Any]] = []

    for item in msg.content:
        if isinstance(item, TextContent):
            blocks.append({"type": "text", "text": item.text})
        elif isinstance(item, ImageContent):
            url = item.url
            if url.startswith("data:"):
                # 解析 base64 data URL → Anthropic 原生格式
                header, encoded = url.split(",", 1)
                media_type = header.split(":")[1].split(";")[0]  # 提取 MIME
                blocks.append({
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": media_type,
                        "data": encoded,
                    },
                })
            else:
                # HTTP URL → Anthropic 支持 url source（较新版本）
                blocks.append({
                    "type": "image",
                    "source": {
                        "type": "url",
                        "url": url,
                    },
                })

    return {"role": "user", "content": blocks}


def quick_vision_message(
    text: str,
    image_path: str,
) -> MultimodalMessage:
    """快速创建包含一张图片的多模态消息。

    示例:
        msg = quick_vision_message("描述这张图表", "chart.png")
        # 然后转换: build_openai_message(msg)

    Args:
        text: 文本提示。
        image_path: 图片文件路径。

    Returns:
        包含文本和图片的 MultimodalMessage。
    """
    return build_user_message(text=text, images=[image_path])


def build_chat_messages(
    user_message: str,
    images: list[str] | None = None,
    provider: str = "openai",
    history: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """构建完整的聊天消息列表，可能包含图片和历史消息。

    Args:
        user_message: 用户的文本输入。
        images: 可选图片 URL/路径列表。
        provider: 目标提供商 —— "openai" 或 "anthropic"。
        history: 之前的消息（保持原样，不做转换）。

    Returns:
        可直接传递给 LLM API 的消息字典列表。
    """
    messages = history or []  # 复制历史消息列表

    if images:
        # 构建多模态消息
        msg = build_user_message(text=user_message, images=images)
        if provider == "anthropic":
            messages.append(build_anthropic_message(msg))
        else:
            messages.append(build_openai_message(msg))
    else:
        # 纯文本消息
        messages.append({"role": "user", "content": user_message})

    return messages