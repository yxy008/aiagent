"""multimodal.types - 多模态类型定义。

定义了多模态消息的核心数据类型，本地支持 OpenAI Vision API 格式：
- ContentType: 内容部分类型（text / image_url / audio_url）
- ImageContent: 图片内容（URL 或本地文件自动转 base64）
- TextContent: 文本内容
- AudioContent: 音频内容（支持 TTS/ASR）
- MultimodalMessage: 混合文本+图片+音频的消息

同时提供到 OpenAI Vision、Anthropic Claude Vision 格式的转换方法。
"""

from __future__ import annotations

import base64
import mimetypes
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any


class ContentType(str, Enum):
    """多模态内容类型枚举。

    - TEXT: 纯文本内容
    - IMAGE_URL: 图片（URL 或 base64 data URL）
    - AUDIO_URL: 音频（base64 data URL）
    """
    TEXT = "text"
    IMAGE_URL = "image_url"
    AUDIO_URL = "audio_url"


class ImageDetail(str, Enum):
    """OpenAI Vision API 图片分辨率细节。

    - AUTO: 自动选择（默认）
    - LOW: 低分辨率（更快、更便宜）
    - HIGH: 高分辨率（更详细，适合 OCR、图表等）
    """
    AUTO = "auto"
    LOW = "low"
    HIGH = "high"


class Voice(str, Enum):
    """OpenAI TTS API 语音选项。

    六种预定义语音风格，各有不同的音色特点。
    """
    ALLOY = "alloy"       # 中性
    ECHO = "echo"         # 柔和
    FABLE = "fable"       # 英式
    ONYX = "onyx"         # 深沉
    NOVA = "nova"         # 温暖
    SHIMMER = "shimmer"   # 清亮


class AudioFormat(str, Enum):
    """音频格式枚举 —— 用于 TTS 输出和 ASR 输入。

    支持 OpenAI TTS/Whisper API 的所有格式。
    """
    MP3 = "mp3"
    OPUS = "opus"
    AAC = "aac"
    FLAC = "flac"
    WAV = "wav"
    PCM = "pcm"


@dataclass
class ImageContent:
    """多模态消息中的图片内容。

    支持三种创建方式：
    - from_url(): 从 HTTP(S) URL 创建
    - from_file(): 从本地文件自动转 base64 data URL
    - from_bytes(): 从内存字节创建

    Attributes:
        url: 图片 URL。可以是 http(s):// URL 或 data: 协议的 base64 URL。
        detail: OpenAI Vision 图片分辨率细节。
    """

    url: str = ""                        # HTTP(S) URL 或 data:image/...;base64,... URL
    detail: ImageDetail = ImageDetail.AUTO

    def to_dict(self) -> dict[str, Any]:
        """转换为 OpenAI Vision API 格式的图片部分。

        Returns:
            {"type": "image_url", "image_url": {"url": "...", "detail": "auto"}}
        """
        return {
            "type": "image_url",
            "image_url": {
                "url": self.url,
                "detail": self.detail.value,
            },
        }

    @classmethod
    def from_file(cls, file_path: str, detail: ImageDetail = ImageDetail.AUTO) -> "ImageContent":
        """从本地图片文件创建 —— 自动转换为 base64 data URL。

        流程：读取文件 → 猜测 MIME 类型 → base64 编码 → 构建 data URL。

        Args:
            file_path: 本地图片文件路径。
            detail: 图片分辨率细节。

        Returns:
            ImageContent 实例。

        Raises:
            FileNotFoundError: 文件不存在时抛出。
        """
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"Image not found: {file_path}")

        # 根据文件扩展名猜测 MIME 类型，默认为 image/png
        mime_type = mimetypes.guess_type(file_path)[0] or "image/png"
        with open(file_path, "rb") as f:
            data = base64.b64encode(f.read()).decode("ascii")  # base64 编码

        return cls(url=f"data:{mime_type};base64,{data}", detail=detail)

    @classmethod
    def from_bytes(cls, data: bytes, mime_type: str = "image/png", detail: ImageDetail = ImageDetail.AUTO) -> "ImageContent":
        """从内存中的图片字节创建。

        Args:
            data: 图片原始字节数据。
            mime_type: MIME 类型，如 "image/png"、"image/jpeg"。
            detail: 图片分辨率细节。

        Returns:
            ImageContent 实例。
        """
        encoded = base64.b64encode(data).decode("ascii")
        return cls(url=f"data:{mime_type};base64,{encoded}", detail=detail)

    @classmethod
    def from_url(cls, url: str, detail: ImageDetail = ImageDetail.AUTO) -> "ImageContent":
        """从公网 HTTP(S) URL 创建 —— URL 直接传递给 OpenAI。

        Args:
            url: 公网可访问的图片 URL。
            detail: 图片分辨率细节。

        Returns:
            ImageContent 实例。
        """
        return cls(url=url, detail=detail)


@dataclass
class TextContent:
    """多模态消息中的文本部分。

    Attributes:
        text: 文本内容。
    """

    text: str

    def to_dict(self) -> dict[str, Any]:
        """转换为 OpenAI Vision API 格式的文本部分。

        Returns:
            {"type": "text", "text": "..."}
        """
        return {"type": "text", "text": self.text}


@dataclass
class AudioContent:
    """音频内容 —— 用于 TTS（文本转语音）和 ASR（语音转文本）。

    支持从文件加载和从内存构建。

    Attributes:
        data: 原始音频字节数据。
        format: 音频格式（MP3/WAV/Opus 等）。
        sample_rate: 采样率（Hz），默认 24000。
        source_url: 原始来源 URL（如果从 URL 加载）。
        transcript: 语音识别后的文本（由 ASR 填充）。
    """

    data: bytes = field(default_factory=bytes, repr=False)  # 原始音频字节，repr 中不显示
    format: AudioFormat = AudioFormat.WAV
    sample_rate: int = 24000  # TTS 默认采样率
    source_url: str = ""      # 原始来源 URL
    transcript: str = ""      # ASR 转录结果

    def to_data_url(self) -> str:
        """将音频转换为 base64 data URL。

        Returns:
            如 "data:audio/mp3;base64,AAAA..." 的 data URL 字符串。
        """
        mime = f"audio/{self.format.value}"
        encoded = base64.b64encode(self.data).decode("ascii")
        return f"data:{mime};base64,{encoded}"

    @classmethod
    def from_file(cls, file_path: str) -> "AudioContent":
        """从本地音频文件加载。

        自动根据文件扩展名推断音频格式。

        Args:
            file_path: 音频文件路径。

        Returns:
            AudioContent 实例。

        Raises:
            FileNotFoundError: 文件不存在时抛出。
        """
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"Audio not found: {file_path}")
        suffix = path.suffix.lstrip(".")  # 获取扩展名（不含点号）
        fmt = AudioFormat(suffix) if suffix in AudioFormat.__members__.values() else AudioFormat.WAV
        with open(path, "rb") as f:
            data = f.read()
        return cls(data=data, format=fmt, source_url=str(path))


@dataclass
class MultimodalMessage:
    """多模态消息 —— 可包含文本 + 图片 + 音频的混合内容。

    这是用户发送（或 Agent 接收）的多模态消息的统一表示。
    支持链式调用添加内容，并提供到 OpenAI、Anthropic 格式的转换。

    Attributes:
        role: 消息角色（"user" | "assistant" | "system"）。
        content: 内容部分列表（TextContent | ImageContent | AudioContent）。
        metadata: 扩展元数据。
    """

    role: str = "user"  # 消息角色
    content: list[TextContent | ImageContent | AudioContent] = field(default_factory=list)  # 内容列表
    metadata: dict[str, Any] = field(default_factory=dict)

    def add_text(self, text: str) -> "MultimodalMessage":
        """添加文本部分（链式调用）。

        Args:
            text: 文本内容。

        Returns:
            self，支持链式调用。
        """
        self.content.append(TextContent(text=text))
        return self

    def add_image_url(self, url: str, detail: ImageDetail = ImageDetail.AUTO) -> "MultimodalMessage":
        """添加图片 URL（链式调用）。

        Args:
            url: 图片 URL。
            detail: 分辨率细节。

        Returns:
            self。
        """
        self.content.append(ImageContent(url=url, detail=detail))
        return self

    def add_image_file(self, file_path: str, detail: ImageDetail = ImageDetail.AUTO) -> "MultimodalMessage":
        """添加本地图片文件（链式调用）—— 自动转 base64。

        Args:
            file_path: 本地图片文件路径。
            detail: 分辨率细节。

        Returns:
            self。
        """
        self.content.append(ImageContent.from_file(file_path, detail))
        return self

    def to_openai_format(self) -> list[dict[str, Any]]:
        """转换为 OpenAI Vision API 消息格式。

        返回的内容数组可直接作为 OpenAI Chat API 的 content 参数。

        Returns:
            [{"type": "text", "text": "..."}, {"type": "image_url", "image_url": {...}}]
        """
        parts: list[dict[str, Any]] = []
        for item in self.content:
            parts.append(item.to_dict())
        return parts

    def to_anthropic_format(self) -> list[dict[str, Any]]:
        """转换为 Anthropic Claude Vision 消息格式。

        Claude 的 content block 格式：
        - 文本: {"type": "text", "text": "..."}
        - base64 图片: {"type": "image", "source": {"type": "base64", "media_type": "...", "data": "..."}}
        - URL 图片: {"type": "image_url", "image_url": {"url": "..."}}

        Returns:
            Anthropic 格式的 content blocks 列表。
        """
        blocks: list[dict[str, Any]] = []
        for item in self.content:
            if isinstance(item, TextContent):
                blocks.append({"type": "text", "text": item.text})
            elif isinstance(item, ImageContent):
                url = item.url
                if url.startswith("data:"):
                    # 解析 base64 data URL 并转换为 Anthropic 格式
                    header, encoded = url.split(",", 1)  # 分离 header 和 base64 数据
                    media_type = header.split(":")[1].split(";")[0]  # 提取 MIME 类型
                    blocks.append({
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": media_type,
                            "data": encoded,
                        },
                    })
                else:
                    # Anthropic 要求 base64，HTTP URL 可能需要额外处理
                    blocks.append({
                        "type": "image_url",
                        "image_url": {"url": url},
                    })
        return blocks

    def has_images(self) -> bool:
        """检查消息是否包含图片内容。

        Returns:
            如果有任何 ImageContent 则返回 True。
        """
        return any(isinstance(c, ImageContent) for c in self.content)

    def has_audio(self) -> bool:
        """检查消息是否包含音频内容。

        Returns:
            如果有任何 AudioContent 则返回 True。
        """
        return any(isinstance(c, AudioContent) for c in self.content)

    def text_content(self) -> str:
        """提取所有文本部分的拼接内容。

        Returns:
            所有文本部分用空格连接的结果。
        """
        return " ".join(c.text for c in self.content if isinstance(c, TextContent))