"""multimodal.audio_handler - 音频处理器（TTS + ASR）。

提供文本转语音（TTS）和语音转文本（ASR）功能：

TTS（Text-to-Speech）：使用 OpenAI TTS API
- 模型：tts-1（快速）或 tts-1-hd（高质量）
- 六种语音：alloy, echo, fable, onyx, nova, shimmer
- 速度范围：0.25 ~ 4.0
- 输出格式：MP3, Opus, AAC, FLAC, WAV, PCM

ASR（Automatic Speech Recognition）：使用 OpenAI Whisper API
- 模型：whisper-1
- 支持语言指定和引导提示
- 支持文件路径、字节和 AudioContent 三种输入
"""

from __future__ import annotations

import base64
import io
import os
from pathlib import Path
from typing import Any

import structlog

from src.multimodal.types import AudioContent, AudioFormat, Voice

logger = structlog.get_logger(__name__)

# OpenAI Audio API 基础 URL —— 使用与 Chat API 相同的 API Key
OPENAI_AUDIO_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")


async def text_to_speech(
    text: str,
    voice: Voice = Voice.NOVA,
    model: str = "tts-1",
    speed: float = 1.0,
    output_format: AudioFormat = AudioFormat.MP3,
    api_key: str | None = None,
    base_url: str | None = None,
) -> AudioContent:
    """使用 OpenAI TTS API 将文本转换为语音。

    注意：tts-1 模型有 4096 字符的输入上限。

    Args:
        text: 要转换的文本（tts-1 最大 4096 字符）。
        voice: 语音选项（alloy/echo/fable/onyx/nova/shimmer）。
        model: TTS 模型 —— tts-1（更快更便宜）或 tts-1-hd（更高质量）。
        speed: 语速倍率 —— 0.25 到 4.0。
        output_format: 输出音频格式。
        api_key: OpenAI API Key（不提供则从环境变量读取）。
        base_url: 自定义 API 基础 URL（不提供则从环境变量或使用默认 OpenAI URL）。

    Returns:
        包含生成音频字节的 AudioContent 对象。

    Raises:
        ValueError: OPENAI_API_KEY 未设置。
    """
    from openai import AsyncOpenAI

    key = api_key or os.getenv("OPENAI_API_KEY", "")
    if not key:
        raise ValueError("OPENAI_API_KEY not set — required for TTS")

    url = base_url or OPENAI_AUDIO_URL
    client = AsyncOpenAI(api_key=key, base_url=url)

    try:
        response = await client.audio.speech.create(
            model=model,
            voice=voice.value,
            input=text[:4096],  # TTS API 有 4096 字符限制，超出截断
            speed=speed,
            response_format=output_format.value,
        )

        audio_bytes = response.content  # 获取音频原始字节
        logger.info("multimodal.tts_done", voice=voice.value, bytes=len(audio_bytes), text_len=len(text))

        return AudioContent(
            data=audio_bytes,
            format=output_format,
            sample_rate=24000 if model == "tts-1-hd" else 22050,  # tts-1-hd 使用 24kHz，tts-1 使用 22.05kHz
        )

    except Exception as e:
        logger.error("multimodal.tts_error", error=str(e))
        raise


async def speech_to_text(
    audio: AudioContent | str | bytes,
    language: str | None = None,
    model: str = "whisper-1",
    prompt: str = "",
    api_key: str | None = None,
    base_url: str | None = None,
) -> str:
    """使用 OpenAI Whisper API 将语音转录为文本。

    支持三种输入方式：
    - AudioContent 对象
    - 本地文件路径字符串
    - 原始音频字节

    Args:
        audio: 音频输入 —— AudioContent、文件路径或原始字节。
        language: 可选，ISO-639-1 语言代码（如 "en"、"zh"），不提供则自动检测。
        model: Whisper 模型（默认 whisper-1）。
        prompt: 可选的引导提示，用于改善特定词汇的转录质量。
        api_key: OpenAI API Key。
        base_url: 自定义 API 基础 URL。

    Returns:
        转录文本。

    Raises:
        ValueError: OPENAI_API_KEY 未设置，或音频类型不支持。
        FileNotFoundError: 文件路径不存在。
    """
    from openai import AsyncOpenAI

    key = api_key or os.getenv("OPENAI_API_KEY", "")
    if not key:
        raise ValueError("OPENAI_API_KEY not set — required for ASR")

    url = base_url or OPENAI_AUDIO_URL
    client = AsyncOpenAI(api_key=key, base_url=url)

    # 统一处理三种音频输入模式
    if isinstance(audio, str):
        # 模式 1：文件路径
        path = Path(audio)
        if not path.exists():
            raise FileNotFoundError(f"Audio file not found: {audio}")
        audio_bytes = path.read_bytes()
        filename = path.name
    elif isinstance(audio, bytes):
        # 模式 2：原始字节
        audio_bytes = audio
        filename = "audio.wav"
    elif isinstance(audio, AudioContent):
        # 模式 3：AudioContent 对象
        audio_bytes = audio.data
        ext = audio.format.value
        filename = f"audio.{ext}"
    else:
        raise ValueError(f"Unsupported audio type: {type(audio)}")

    try:
        transcript = await client.audio.transcriptions.create(
            model=model,
            file=(filename, audio_bytes, f"audio/{filename.split('.')[-1]}"),  # (文件名, 字节, MIME类型)
            language=language,
            prompt=prompt,
            response_format="text",  # 返回纯文本而非 JSON
        )

        text = str(transcript) if transcript else ""
        logger.info("multimodal.asr_done", chars=len(text), language=language or "auto")
        return text

    except Exception as e:
        logger.error("multimodal.asr_error", error=str(e))
        raise


async def transcribe_file(
    file_path: str,
    language: str | None = None,
    api_key: str | None = None,
    base_url: str | None = None,
) -> str:
    """便捷函数：转录磁盘上的音频文件。

    Args:
        file_path: 音频文件路径。
        language: 可选语言代码。
        api_key: OpenAI API Key。
        base_url: 自定义 API 基础 URL。

    Returns:
        转录文本。
    """
    content = AudioContent.from_file(file_path)
    return await speech_to_text(content, language=language, api_key=api_key, base_url=base_url)


def save_audio(audio: AudioContent, file_path: str) -> str:
    """将 AudioContent 保存到磁盘文件。

    Args:
        audio: AudioContent 对象。
        file_path: 目标文件路径。

    Returns:
        保存后的文件路径。
    """
    path = Path(file_path)
    path.parent.mkdir(parents=True, exist_ok=True)  # 确保目录存在
    path.write_bytes(audio.data)  # 写入原始字节
    logger.info("multimodal.audio_saved", path=str(path), bytes=len(audio.data))
    return str(path)


def audio_to_base64(audio: AudioContent) -> str:
    """将 AudioContent 编码为 base64 data URL 字符串。

    Args:
        audio: AudioContent 对象。

    Returns:
        base64 data URL 字符串。
    """
    return audio.to_data_url()