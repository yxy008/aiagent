"""Agent API 的 Pydantic 请求与响应模型。

本模块定义了所有 API 端点使用的数据模型，包括：
- ChatRequest / ChatResponse：对话请求与响应
- SessionSummary / SessionListResponse / SessionDetailResponse：会话管理
- ToolInfo / ToolListResponse：工具列表
- HealthResponse：健康检查
- MultimodalChatRequest / TTSRequest / ASRRequest：多模态
- Feedback 相关：RLHF 反馈收集
"""

# Any 类型用于接受任意类型的值（如工具调用参数的动态类型）
from typing import Any

# Pydantic BaseModel 是数据模型基类，Field 用于添加字段校验和元数据
from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    """对话请求模型。

    用户通过此模型向 Agent 发送消息，支持流式和非流式两种模式。
    可选参数允许覆盖默认模型、温度等配置。
    """
    # 用户输入的自然语言消息，必填，长度 1-10000 字符
    message: str = Field(..., description="The user's natural language message", min_length=1, max_length=10000)
    # 已有的会话 ID，用于多轮对话续接。为 None 时自动创建新会话
    session_id: str | None = Field(None, description="Existing session ID for multi-turn conversations")
    # 是否通过 SSE（Server-Sent Events）流式返回响应
    stream: bool = Field(False, description="Whether to stream the response via SSE")
    # 可选的历史对话记录，格式为 [{"role": "user/assistant", "content": "..."}]
    history: list[dict[str, str]] | None = Field(
        None, description="Optional conversation history as list of {role, content}"
    )
    # 覆盖默认 LLM 模型（如 "gpt-4o", "claude-3-opus" 等）
    model: str | None = Field(None, description="Override the default model for this request")
    # 覆盖默认温度参数，范围 0.0-2.0，越高输出越随机
    temperature: float | None = Field(None, ge=0.0, le=2.0, description="Override default temperature")


class ToolCallDetail(BaseModel):
    """单次工具调用详情。

    记录 Agent 在 ReAct 循环中调用某个工具时的具体信息，
    包括工具名称、传入参数、执行结果、错误信息和耗时。
    """
    # 被调用的工具名称
    tool: str
    # 传给该工具的参数（Key-Value 字典）
    arguments: dict[str, Any]
    # 工具执行结果摘要（成功时为可读文本）
    result_summary: str | None = None
    # 错误信息（失败时）
    error: str | None = None
    # 迭代轮次
    iteration: int = 0
    # 执行耗时（毫秒）
    duration_ms: int | None = None


class ChatResponse(BaseModel):
    """对话响应模型。

    Agent 完成 ReAct 推理循环后返回的完整结果，包含：
    最终回复文本、推理迭代次数、工具调用记录、Token 消耗和错误信息。
    """
    # 会话 ID，客户端可凭此 ID 继续对话
    session_id: str = Field(..., description="Session ID for follow-up messages")
    # Agent 的最终文本回复
    response: str = Field(..., description="The agent's final text response")
    # ReAct 循环迭代次数（思考-行动-观察的轮数）
    iterations: int = Field(..., description="Number of ReAct loop iterations")
    # 本次对话中所有的工具调用记录，默认空列表
    tool_calls: list[ToolCallDetail] = Field(default_factory=list)
    # Token 使用统计信息（prompt_tokens, completion_tokens, total_tokens 等）
    tokens: dict[str, Any] = Field(default_factory=dict)
    # 执行过程中的错误记录列表
    errors: list[dict[str, Any]] = Field(default_factory=list)
    # 消息唯一标识，用于 RLHF 反馈评分关联
    message_id: str = ""
    # 完整 System Prompt
    system_prompt: str | None = Field(None, description="Full system prompt sent to LLM")
    # 按轮次分组的推理过程
    rounds: list[dict[str, Any]] | None = Field(None, description="Per-round reasoning details")
    # 完整对话消息上下文
    messages_context: list[dict[str, Any]] | None = Field(None, description="Full messages context sent to LLM")
    # 最终回答生成方式说明
    final_prompt_type: str | None = Field(None, description="How the final answer was generated")


class SessionSummary(BaseModel):
    """会话摘要模型。

    用于会话列表展示，只包含关键信息而不包含完整的消息历史。
    """
    # 会话唯一标识
    session_id: str
    # 会话创建时间（ISO 8601 格式字符串）
    created_at: str
    # 会话状态（如 "active", "completed" 等）
    status: str
    # 该会话中的消息数量
    message_count: int
    # 会话标题
    title: str = ""


class SessionListResponse(BaseModel):
    """会话列表响应模型。

    返回所有会话的摘要信息列表。
    """
    # 会话摘要数组
    sessions: list[SessionSummary]


class SessionDetailResponse(BaseModel):
    """会话详情响应模型。

    返回单个会话的完整信息，包括所有消息历史和性能指标。
    """
    # 会话唯一标识
    session_id: str
    # 会话创建时间
    created_at: str
    # 会话最后更新时间
    updated_at: str
    # 会话状态
    status: str
    # 会话标题
    title: str = ""
    # 完整消息列表，每条消息为字典格式
    messages: list[dict[str, Any]]
    # 性能指标（如 Token 用量、耗时等）
    metrics: dict[str, Any]


class ToolInfo(BaseModel):
    """单个工具信息模型。

    描述某个可用工具的元数据信息。
    """
    # 工具名称（唯一标识）
    name: str
    # 工具功能描述
    description: str
    # 工具参数的 JSON Schema 定义
    parameters: dict[str, Any]
    # 工具分类（如 "web", "math", "file" 等）
    category: str
    # 中文展示名
    display_name: str = ""
    # 中文描述
    description_zh: str = ""
    # 中文分类
    category_zh: str = ""


class ToolListResponse(BaseModel):
    """工具列表响应模型。

    返回系统中所有可用工具的信息。
    """
    # 工具信息数组
    tools: list[ToolInfo]


class ToolConfigItem(BaseModel):
    """工具配置项模型。

    包含工具的启用状态和可用状态。
    """
    # 工具名称
    name: str
    # 用户是否启用
    enabled: bool
    # 工具是否可用（依赖 API Key 等配置）
    available: bool
    # 中文展示名
    display_name: str = ""
    # 中文描述
    description_zh: str = ""
    # 中文分类
    category_zh: str = ""


class ToolConfigResponse(BaseModel):
    """工具配置响应模型。

    返回所有工具的启停状态。
    """
    tools: list[ToolConfigItem]


class ToolConfigUpdateRequest(BaseModel):
    """工具配置更新请求模型。

    批量更新工具的启停状态，只更新请求中包含的工具。
    """
    # 工具名 -> 是否启用
    tools: dict[str, bool]


class ToolConfigUpdateResponse(BaseModel):
    """工具配置更新响应模型。

    返回更新操作的结果。
    """
    # 是否成功
    success: bool
    # 已更新的工具名列表
    updated: list[str]


class HealthResponse(BaseModel):
    """健康检查响应模型。

    返回系统运行状态和关键配置信息。
    """
    # 服务状态，正常为 "ok"
    status: str = "ok"
    # 当前使用的 LLM 模型名称
    model: str
    # LLM 提供商（如 "openai", "anthropic" 等）
    provider: str
    # 已注册的可用工具数量
    tools: int
    # 服务版本号
    version: str = "2.0.0"


class ErrorDetail(BaseModel):
    """错误详情模型。

    统一的错误响应格式。
    """
    # 错误简要描述
    error: str
    # 错误详细信息，可能为 None
    detail: str | None = None
    # 错误码（如 "VALIDATION_ERROR", "INTERNAL_ERROR" 等）
    code: str | None = None


# ── 多模态相关模型 ──


class MultimodalChatRequest(BaseModel):
    """多模态对话请求模型。

    支持同时发送文本和图片给 Agent 进行视觉理解。
    """
    # 用户文本消息，可以为空（纯图片对话场景）
    text: str = Field("", description="The user's text message (can be empty for image-only)")
    # 图片列表，每项为图片 URL 或本地文件路径
    images: list[str] | None = Field(None, description="List of image URLs or local file paths")
    # 会话 ID，用于多轮对话
    session_id: str | None = Field(None, description="Existing session ID for multi-turn")
    # 覆盖默认模型
    model: str | None = Field(None, description="Override the default model")


class TTSRequest(BaseModel):
    """文本转语音（TTS）请求模型。

    将文本转换为语音音频文件。
    """
    # 需要转换为语音的文本，长度 1-4096 字符
    text: str = Field(..., description="Text to convert to speech", min_length=1, max_length=4096)
    # 语音音色，可选：alloy, echo, fable, onyx, nova, shimmer
    voice: str = Field("nova", description="Voice: alloy, echo, fable, onyx, nova, shimmer")
    # 语速倍率，范围 0.25-4.0，1.0 为正常语速
    speed: float = Field(1.0, ge=0.25, le=4.0, description="Speech speed")


class ASRRequest(BaseModel):
    """语音转文本（ASR）请求模型。

    将音频文件转录为文本。
    """
    # 音频文件在磁盘上的路径
    file_path: str = Field(..., description="Path to audio file on disk")
    # 音频语言代码，如 "en"（英语）、"zh"（中文），None 表示自动检测
    language: str | None = Field(None, description="ISO-639-1 language code (e.g. en, zh)")


# ── RLHF 反馈相关模型 ──


class FeedbackRequest(BaseModel):
    """RLHF 反馈请求模型。

    用户对 Agent 回复进行评分，用于收集偏好数据以进行 DPO/RLHF 训练。
    """
    # 消息 ID（来自 ChatResponse 中的消息标识）
    message_id: str = Field(..., description="Message ID from chat response")
    # 评分类型：thumbs（点赞/踩）、stars（星级评分）、pairwise（成对比较）
    rating_type: str = Field("thumbs", description="thumbs, stars, pairwise")
    # 评分值：thumbs 为 0-1，stars 为 1-5
    score: float | None = Field(None, description="Score: 0-1 for thumbs, 1-5 for stars")
    # 可选的文字评论
    comment: str = Field("", description="Optional comment")
    # 成对比较模式下，用户偏好的选项索引（0 或 1）
    preferred_index: int | None = Field(None, description="0 or 1 for pairwise")


class FeedbackResponse(BaseModel):
    """反馈响应模型。

    反馈提交成功后的返回信息。
    """
    # 反馈记录唯一 ID
    id: str
    # 被评分的消息 ID
    message_id: str
    # 评分详情
    rating: dict[str, Any]
    # 反馈处理状态
    status: str


class PreferenceExportRequest(BaseModel):
    """偏好数据导出请求模型。

    用于导出 RLHF 训练所需的偏好数据。
    """
    # 导出格式：huggingface（HuggingFace 格式）、openai（OpenAI 格式）、jsonl（JSON Lines）、all（全部格式）
    format: str = Field("all", description="huggingface, openai, jsonl, all")
    # 输出目录路径
    output_dir: str = Field("data/", description="Output directory")
    # 偏好对的最小分数差值，用于过滤低质量对比数据
    min_score_delta: float = Field(1.0, description="Min score difference for preference pairs")
    # 最大导出偏好对数量
    limit: int = Field(1000, description="Max pairs")