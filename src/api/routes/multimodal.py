"""多模态端点 -- 支持视觉对话、文本转语音（TTS）、语音转文本（ASR）和图片上传。

端点列表：
- POST /agent/chat/multimodal: 带图片的多模态对话
- POST /agent/audio/speak: 文本转语音
- POST /agent/audio/transcribe: 语音转文本（文件路径）
- POST /agent/audio/transcribe/upload: 语音转文本（文件上传）
- POST /agent/images/upload: 图片上传
"""

import base64
import os
import tempfile
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile, File
from fastapi.responses import Response

from src.agent.runtime import AgentRuntime
from src.api.schemas import MultimodalChatRequest, TTSRequest, ASRRequest, ChatResponse
from src.multimodal.image_handler import is_supported_format

MAX_IMAGE_SIZE = 20 * 1024 * 1024

router = APIRouter(prefix="/agent", tags=["Multimodal"])


async def get_agent(request: Request) -> AgentRuntime:
    """FastAPI 依赖项：从应用状态中获取 AgentRuntime 实例。

    Args:
        request: FastAPI 请求对象

    Returns:
        AgentRuntime 实例
    """
    return request.app.state.agent


@router.post("/chat/multimodal", response_model=ChatResponse)
async def multimodal_chat(
    body: MultimodalChatRequest,  # 多模态对话请求（文本 + 可选图片）
    agent: AgentRuntime = Depends(get_agent),
) -> ChatResponse:
    """多模态对话：发送带图片的消息给 Agent 进行视觉理解。

    支持同一请求中发送多张图片，Agent 可以理解图片内容并结合文本进行推理。
    图片可以通过 URL 或本地文件路径提供。

    Args:
        body: 多模态聊天请求，包含文本和可选的图片列表
        agent: Agent 运行时实例（依赖注入）

    Returns:
        ChatResponse: Agent 的多模态对话结果

    Raises:
        HTTPException(500): 多模态对话处理异常
    """
    try:
        # 调用 Agent 的多模态对话方法，支持文本 + 图片输入
        result = await agent.chat_multimodal(
            text=body.text,  # 用户文本输入
            images=body.images,  # 图片 URL 或文件路径列表
            session_id=body.session_id,  # 会话 ID
        )
    except Exception as e:
        from fastapi import HTTPException
        raise HTTPException(status_code=500, detail=f"Multimodal chat error: {e}")

    # 构造标准的 ChatResponse 返回
    return ChatResponse(
        session_id=result["session_id"],
        message_id=str(uuid.uuid4()),
        response=result["response"],
        iterations=result["iterations"],
        tool_calls=result.get("tool_calls", []),
        tokens=result.get("tokens", {}),
        errors=result.get("errors", []),
    )


@router.post("/audio/speak")
async def text_to_speech(
    body: TTSRequest,  # TTS 请求（文本、音色、语速）
    agent: AgentRuntime = Depends(get_agent),
):
    """文本转语音：将文本转换为语音音频并返回音频字节流。

    支持的音色：alloy, echo, fable, onyx, nova, shimmer。
    语速可调范围：0.25x 到 4.0x。

    Args:
        body: TTS 请求，包含文本内容和语音参数
        agent: Agent 运行时实例（依赖注入）

    Returns:
        Response: 包含音频二进制数据的 HTTP 响应，Content-Type 为 audio/* 格式

    Raises:
        HTTPException(500): TTS 处理异常
    """
    # 延迟导入 TTS 相关模块
    from src.multimodal.audio_handler import text_to_speech as tts  # TTS 核心函数
    from src.multimodal.types import Voice  # 语音音色枚举类型

    # 将字符串音色转换为 Voice 枚举值
    try:
        voice = Voice(body.voice)
    except ValueError:
        # 如果音色参数无效，回退到默认音色 NOVA
        voice = Voice.NOVA

    try:
        # 调用 TTS 函数生成音频
        audio = await tts(text=body.text, voice=voice, speed=body.speed)
    except Exception as e:
        from fastapi import HTTPException
        raise HTTPException(status_code=500, detail=f"TTS error: {e}")

    # 返回音频数据作为 HTTP 响应（支持以附件形式下载）
    return Response(
        content=audio.data,  # 音频二进制数据
        media_type=f"audio/{audio.format.value}",  # 媒体类型（如 audio/mp3）
        headers={"Content-Disposition": f"attachment; filename=speech.{audio.format.value}"},  # 文件下载名
    )


@router.post("/audio/transcribe")
async def speech_to_text(
    body: ASRRequest,  # ASR 请求（音频文件路径、可选语言）
    agent: AgentRuntime = Depends(get_agent),
):
    """语音转文本：将音频文件转录为文本。

    支持指定音频语言代码（如 "en"、"zh"）或自动检测。
    支持的文件格式取决于底层 ASR 引擎（通常为 Whisper 兼容格式）。

    Args:
        body: ASR 请求，包含音频文件路径和可选的语言代码
        agent: Agent 运行时实例（依赖注入）

    Returns:
        dict: 包含转录文本和检测到的语言的字典

    Raises:
        HTTPException(404): 音频文件不存在
        HTTPException(500): ASR 处理异常
    """
    # 延迟导入 ASR 相关模块
    from src.multimodal.audio_handler import transcribe_file  # 文件转录函数

    try:
        # 调用转录函数处理音频文件
        text = await transcribe_file(file_path=body.file_path, language=body.language)
    except FileNotFoundError as e:
        # 音频文件路径不存在
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        from fastapi import HTTPException
        raise HTTPException(status_code=500, detail=f"ASR error: {e}")

    # 返回转录结果，language 为 None 时显示 "auto" 表示自动检测
    return {"text": text, "language": body.language or "auto"}


async def upload_image(file: UploadFile) -> dict:
    """图片上传：接收图片文件，返回 base64 data URL。

    参数:
        file: 上传的图片文件

    返回:
        包含 url/filename/size 的字典

    异常:
        HTTPException(400): 格式不支持或文件过大
    """
    if not file.content_type or not is_supported_format(file.content_type):
        raise HTTPException(status_code=400, detail=f"不支持的图片格式: {file.content_type}")

    content = await file.read()
    if len(content) > MAX_IMAGE_SIZE:
        raise HTTPException(status_code=400, detail=f"图片大小超过限制（最大 {MAX_IMAGE_SIZE // 1024 // 1024}MB）")

    b64 = base64.b64encode(content).decode("utf-8")
    data_url = f"data:{file.content_type};base64,{b64}"

    return {
        "url": data_url,
        "filename": file.filename or "image",
        "size": len(content),
    }


@router.post("/images/upload")
async def upload_image_endpoint(file: UploadFile = File(...)):
    """图片上传端点。"""
    return await upload_image(file)


async def transcribe_upload(file: UploadFile, language: str | None = None) -> dict:
    """ASR 文件上传：接收音频文件，转录为文本。

    参数:
        file: 上传的音频文件
        language: 可选语言代码

    返回:
        包含 text/language 的字典
    """
    from src.multimodal.audio_handler import speech_to_text
    from src.multimodal.types import AudioContent, AudioFormat

    content = await file.read()

    tmp_path = None
    try:
        suffix = ".webm"
        if file.content_type:
            ext_map = {
                "audio/wav": ".wav",
                "audio/mpeg": ".mp3",
                "audio/mp3": ".mp3",
                "audio/ogg": ".ogg",
                "audio/webm": ".webm",
                "audio/x-m4a": ".m4a",
            }
            suffix = ext_map.get(file.content_type, suffix)

        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(content)
            tmp_path = tmp.name

        text = await speech_to_text(tmp_path, language=language)
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)

    return {"text": text, "language": language or "auto"}


@router.post("/audio/transcribe/upload")
async def transcribe_upload_endpoint(
    file: UploadFile = File(...),
    language: str | None = None,
):
    """ASR 文件上传端点。"""
    return await transcribe_upload(file, language)