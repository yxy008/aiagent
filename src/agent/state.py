"""Agent 状态数据类模块 — ReAct 推理循环的核心数据模型。

本模块定义了 Agent 运行时的三种核心数据结构：
- Message: 单条对话消息，支持多角色和多模态内容
- AgentState: 单次推理循环中的可变状态追踪
- SessionState: 跨多轮对话持久化的会话数据
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


@dataclass
class Message:
    """单条对话消息数据类。

    表示 Agent 对话中的一个消息单元，支持四种角色：
    - system: 系统提示
    - user: 用户消息
    - assistant: 助手回复（可能包含工具调用请求）
    - tool: 工具执行结果
    """

    role: str  # "system" | "user" | "assistant" | "tool"
    content: str | None = None
    tool_calls: list[dict[str, Any]] | None = None
    tool_call_id: str | None = None
    message_id: str | None = None
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    rounds: list[dict[str, Any]] | None = None  # 按轮次分组的推理过程（持久化到会话历史）
    system_prompt: str | None = None  # 本轮使用的 System Prompt

    def to_dict(self) -> dict[str, Any]:
        """将消息转换为字典格式，用于 LLM API 调用。

        Returns:
            dict: 包含 role 及其他非空字段的字典。
        """
        result: dict[str, Any] = {"role": self.role}
        if self.content is not None:
            result["content"] = self.content
        if self.tool_calls is not None:
            result["tool_calls"] = self.tool_calls
        if self.tool_call_id is not None:
            result["tool_call_id"] = self.tool_call_id
        if self.message_id is not None:
            result["message_id"] = self.message_id
        if self.rounds is not None:
            result["rounds"] = self.rounds
        if self.system_prompt is not None:
            result["system_prompt"] = self.system_prompt
        return result


@dataclass
class AgentState:
    """单次推理循环的可变状态数据类。

    追踪 ReAct 循环在一次用户请求中的完整执行过程，
    包括消息列表、迭代计数、工具调用历史和最终结果。
    每次用户输入都会创建一个新的 AgentState 实例。
    """

    messages: list[Message] = field(default_factory=list)  # 本轮对话的所有消息记录
    iteration_count: int = 0  # 当前推理循环已执行的迭代次数（Think→Act→Observe 为一轮）
    tool_call_history: list[dict[str, Any]] = field(default_factory=list)  # 本轮所有工具调用的历史记录
    is_complete: bool = False  # 标记本轮推理是否已完成（达到终止条件或产生最终回答）
    final_response: str | None = None  # 最终回复文本，推理尚未完成时为 None
    errors: list[dict[str, Any]] = field(default_factory=list)  # 本轮执行过程中收集到的错误列表
    empty_response_retries: int = 0  # LLM 返回空响应后的重试次数
    round_llm_contents: dict[int, str] = field(default_factory=dict)  # 每轮推理中 LLM 的推理文本 {轮次: 内容}
    round_llm_raw_responses: dict[int, dict] = field(default_factory=dict)  # 每轮推理中 LLM 的原始响应 {轮次: raw_response}

    def add_user_message(self, content: str) -> None:
        """添加一条用户消息到消息列表。"""
        self.messages.append(Message(role="user", content=content))

    def add_assistant_message(self, content: str | None, tool_calls: list[dict] | None = None) -> None:
        """添加一条助手消息到消息列表，可选携带工具调用请求。"""
        self.messages.append(
            Message(role="assistant", content=content, tool_calls=tool_calls)
        )

    def add_tool_result(self, tool_call_id: str, content: str) -> None:
        """添加一条工具执行结果消息到消息列表。

        Args:
            tool_call_id: 对应的工具调用 id，用于 LLM 将结果与请求关联。
            content: 工具执行返回的结果文本。
        """
        self.messages.append(
            Message(role="tool", content=content, tool_call_id=tool_call_id)
        )

    def record_tool_call(self, name: str, args: dict, result: Any, error: str | None = None, duration_ms: int = 0) -> None:
        """记录一次工具调用到历史中，用于追踪和去重检测。

        Args:
            name: 工具名称。
            args: 调用参数。
            result: 执行结果（成功时）。
            error: 错误信息（失败时）。
            duration_ms: 执行耗时（毫秒）。
        """
        result_summary = None
        if not error and result is not None:
            if isinstance(result, dict) and "content" in result:
                result_summary = result["content"]
            else:
                result_summary = str(result)
        self.tool_call_history.append({
            "iteration": self.iteration_count,
            "tool_name": name,
            "arguments": args,
            "result_summary": result_summary,
            "error": error,
            "duration_ms": duration_ms,
        })

    def check_duplicate_call(self, name: str, args: dict) -> bool:
        """检查相同的工具+参数组合是否已经被调用过，用于防止无限循环。

        Args:
            name: 工具名称。
            args: 调用参数。

        Returns:
            如果该组合已存在则返回 True，否则返回 False。
        """
        for entry in self.tool_call_history:
            # 同时比较工具名称和参数，避免相同工具不同参数的调用被误判为重复
            if entry["tool_name"] == name and entry["arguments"] == args:
                return True
        return False

    def build_rounds(self) -> list[dict[str, Any]]:
        """按推理轮次分组构建工具调用信息。

        将 tool_call_history 中的记录按 iteration 字段分组，
        每轮包含 LLM 推理文本、原始响应和该轮的工具调用列表。

        Returns:
            按轮次分组的列表，每项包含 round/llm_text_content/llm_raw_response/tool_calls。
        """
        if not self.tool_call_history and not self.round_llm_contents:
            return []

        max_round = self.iteration_count
        rounds: list[dict[str, Any]] = []
        for r in range(1, max_round + 1):
            round_tool_calls = [
                {
                    "tool": entry["tool_name"],
                    "arguments": entry["arguments"],
                    "result_summary": entry.get("result_summary"),
                    "error": entry.get("error"),
                    "duration_ms": entry.get("duration_ms", 0),
                    "iteration": entry.get("iteration", 0),
                }
                for entry in self.tool_call_history
                if entry.get("iteration") == r
            ]
            rounds.append({
                "round": r,
                "llm_text_content": self.round_llm_contents.get(r, ""),
                "llm_raw_response": self.round_llm_raw_responses.get(r),
                "tool_calls": round_tool_calls,
            })
        return rounds

    def build_messages_context(self) -> list[dict[str, Any]]:
        """构建完整对话消息上下文，用于前端展示发送给 LLM 的完整消息列表。

        Returns:
            消息上下文列表，每项包含 index/role/content/tool_calls(如有)。
        """
        context: list[dict[str, Any]] = []
        for i, msg in enumerate(self.messages):
            entry: dict[str, Any] = {
                "index": i,
                "role": msg.role,
                "content": msg.content or "",
            }
            if msg.tool_calls:
                entry["tool_calls"] = [
                    {
                        "tool_name": tc.get("function", {}).get("name", tc.get("name", "")),
                        "arguments": tc.get("function", {}).get("arguments", tc.get("arguments", {})),
                    }
                    for tc in msg.tool_calls
                ]
            context.append(entry)
        return context


@dataclass
class SessionState:
    """持久化会话数据类，跨多轮用户对话保持状态。

    与 AgentState 不同，SessionState 的生命周期跨越多个用户回合，
    保存完整的对话历史和累积的统计指标。
    """

    session_id: str = field(default_factory=lambda: str(uuid.uuid4()))  # 会话唯一标识符，自动生成 UUID
    user_id: str | None = None  # 关联的用户 id，匿名会话时为 None
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())  # 会话创建时间（UTC ISO 格式）
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())  # 会话最近更新时间
    status: str = "active"  # 会话状态：active（活跃）或 archived（已归档）
    title: str = ""  # 会话标题，首次对话时自动取用户消息前20字符
    messages: list[Message] = field(default_factory=list)  # 该会话的所有历史消息
    metrics: dict[str, Any] = field(default_factory=lambda: {
        "total_iterations": 0,       # 累计推理迭代次数
        "total_input_tokens": 0,     # 累计输入 token 数
        "total_output_tokens": 0,    # 累计输出 token 数
        "total_cost_usd": 0.0,       # 累计费用（美元）
        "tool_invocations": {},      # 各工具的调用次数统计 {工具名: 调用次数}
    })
    config_snapshot: dict[str, Any] = field(default_factory=dict)  # 会话创建时的配置快照

    def to_dict(self) -> dict[str, Any]:
        """将会话数据序列化为字典格式。

        Returns:
            dict: 包含会话 id、用户 id、时间戳、状态、消息和指标的字典。
        """
        return {
            "session_id": self.session_id,
            "user_id": self.user_id,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "status": self.status,
            "title": self.title,
            "messages": [m.to_dict() for m in self.messages],  # 逐条转换消息
            "metrics": self.metrics,
        }

    def add_message(self, message: Message) -> None:
        """添加一条消息到会话历史，同时更新最近修改时间。

        Args:
            message: 要添加的消息对象。
        """
        self.messages.append(message)
        self.updated_at = datetime.now(timezone.utc).isoformat()

    def add_metrics(self, input_tokens: int, output_tokens: int, cost: float = 0.0) -> None:
        """累加本轮推理的资源消耗指标。

        Args:
            input_tokens: 本轮消耗的输入 token 数。
            output_tokens: 本轮生成的输出 token 数。
            cost: 本轮费用（美元），默认 0 表示未启用费用追踪。
        """
        self.metrics["total_input_tokens"] += input_tokens  # 累加输入 token
        self.metrics["total_output_tokens"] += output_tokens  # 累加输出 token
        self.metrics["total_cost_usd"] += cost  # 累加费用
        self.metrics["total_iterations"] += 1  # 每次 LLM 调用递增一次迭代计数

    def record_tool_usage(self, tool_name: str) -> None:
        """记录一次工具调用，更新工具调用次数统计。

        Args:
            tool_name: 被调用的工具名称。
        """
        self.metrics["tool_invocations"][tool_name] = (
            self.metrics["tool_invocations"].get(tool_name, 0) + 1  # 无记录时从 0 开始计数
        )
