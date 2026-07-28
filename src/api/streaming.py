"""SSE（Server-Sent Events）流式输出模块。

在 Agent 执行 ReAct 推理循环的过程中，通过 SSE 协议将事件实时推送给客户端。
支持的事件类型包括：start、think_start、tool_call、tool_result、done、error 等。
"""

import json  # 用于将 Python 字典序列化为 JSON 字符串
# Any 类型用于接受任意类型的值
from typing import Any

# EventSourceResponse 是 sse-starlette 库提供的 SSE 流式响应类
from sse_starlette.sse import EventSourceResponse


def format_sse_event(event: str, data: dict[str, Any]) -> dict[str, str]:
    """将事件名称和数据字典格式化为标准 SSE 事件格式。

    SSE 事件格式要求包含 event（事件类型）和 data（JSON 数据）两个字段。
    ensure_ascii=False 确保中文字符不被转义为 Unicode 编码。

    Args:
        event: SSE 事件类型（如 "start", "done", "error"）
        data: 事件携带的数据字典

    Returns:
        包含 "event" 和 "data" 键的字典，可直接被 EventSourceResponse 发送
    """
    return {"event": event, "data": json.dumps(data, ensure_ascii=False)}


class StreamEmitter:
    """SSE 事件发射器。

    包装一个异步生成器，用于在 Agent 的 ReAct 推理循环过程中
    产生 SSE 格式的事件流。客户端通过 SSE 连接可实时收到：
    - 推理开始通知
    - 每轮思考状态
    - 工具调用和结果
    - 最终答案
    - 错误信息

    用法:
        emitter = StreamEmitter()
        async for sse_event in emitter.stream_agent_response(agent, message, session_id):
            yield sse_event
    """

    async def stream_agent_response(
        self,
        agent_runtime,  # AgentRuntime 实例：提供 LLM 调用、工具执行、会话管理等能力
        message: str,  # 用户输入的消息文本
        session_id: str | None = None,  # 可选的会话 ID
    ):
        """以 SSE 事件流的形式执行 Agent 的 ReAct 推理循环。

        在循环的每个阶段 yield 一条 SSE 事件，客户端可实时展示推理过程。
        事件流序列：start → [think_start → tool_call → tool_result]* → done

        Args:
            agent_runtime: AgentRuntime 实例
            message: 用户消息
            session_id: 可选的会话 ID

        Yields:
            SSE 格式的字典: {"event": "事件类型", "data": "JSON 数据字符串"}
        """
        # 延迟导入，避免循环依赖
        from src.agent.state import SessionState  # 会话状态管理
        from src.memory.session_store import SessionStore  # 会话持久化存储

        # 获取会话存储实例，并获取或创建会话
        store = agent_runtime.session_store
        session = await store.aget_or_create(session_id)

        # ── 构建对话上下文 ──
        # 将工具注册表转换为 OpenAI 兼容的工具定义格式
        tool_defs = agent_runtime.tool_registry.to_openai_format()
        # 构建系统提示词，包含所有可用工具的描述
        system_prompt = agent_runtime.context_manager.build_system_prompt(
            [t.get("function", t) for t in tool_defs]  # 提取 function 部分或直接使用工具定义
        )
        # 组装完整的消息列表：[system_prompt, ...历史消息, 用户新消息]
        messages = agent_runtime.context_manager.assemble_messages(
            system_prompt, session.messages, message
        )

        # 发送开始事件，通知客户端推理已启动
        yield format_sse_event("start", {
            "session_id": session.session_id,
            "message": message,
        })

        # P1: 推送 System Prompt 事件
        if system_prompt:
            yield format_sse_event("system_prompt", {
                "prompt": system_prompt,
                "char_count": len(system_prompt),
            })

        # 延迟导入运行所需的模块
        from src.agent.state import AgentState  # Agent 推理状态机
        import asyncio  # 异步 IO
        import time  # 计时
        import uuid as _uuid

        # 初始化 Agent 状态，追踪迭代次数、工具调用等
        state = AgentState()
        # 记录推理开始时间，用于超时检测
        start_time = time.monotonic()
        loop = agent_runtime.react_loop  # 获取 ReAct 循环处理器引用
        message_id = ""

        # ── ReAct 主循环 ──
        while True:
            # 计算已用时间
            elapsed = time.monotonic() - start_time
            # 检查是否触发停止条件（超时、最大迭代次数等）
            stop_reason = loop.stop.check(state, elapsed)
            if stop_reason:  # 触发强制停止
                yield format_sse_event("warning", {
                    "type": "forced_stop",  # 强制停止类型
                    "reason": stop_reason,  # 停止原因（如 "max_iterations", "timeout"）
                })
                # 强制生成最终答案
                final = await loop._force_final_answer(messages, stop_reason)
                state.is_complete = True  # 标记推理完成
                state.final_response = final  # 保存最终回复
                # 捕获 RLHF 反馈上下文
                if agent_runtime.feedback_collector:
                    ctx = agent_runtime.feedback_collector.capture_context(
                        session_id=session.session_id,
                        user_query=message,
                        agent_response=final or "",
                        agent_iterations=state.iteration_count,
                        tool_calls=[
                            {
                                "tool": h["tool_name"],
                                "arguments": h["arguments"],
                                "result_summary": h.get("result_summary"),
                                "error": h.get("error"),
                                "iteration": h.get("iteration", 0),
                            }
                            for h in state.tool_call_history
                        ],
                        tokens_used=0,
                        latency_ms=(time.monotonic() - start_time) * 1000,
                        model=agent_runtime.settings.llm_model if hasattr(agent_runtime, "settings") else "",
                    )
                    message_id = ctx["message_id"]
                yield format_sse_event("done", {
                    "response": final or "",
                    "iterations": state.iteration_count,
                    "message_id": message_id,
                    "system_prompt": system_prompt,
                    "rounds": state.build_rounds(),
                    "final_prompt_type": "达到最大搜索轮数，系统追加提示词强制生成回答",
                })
                break  # 退出循环

            # 发送思考开始事件（每轮迭代开始时触发）
            yield format_sse_event("think_start", {
                "iteration": state.iteration_count,
            })

            # 调用 LLM 进行推理
            try:
                response = await agent_runtime.llm.chat(messages, tools=tool_defs)
            except Exception as e:
                # LLM 调用异常时发送错误事件并退出循环
                yield format_sse_event("error", {
                    "type": "llm_error",
                    "message": str(e),
                })
                break

            # 迭代计数加 1
            state.iteration_count += 1

            # P0: 推送轮次开始事件
            yield format_sse_event("round_start", {
                "round": state.iteration_count,
            })

            # P0: 推送 LLM 响应事件（含推理文本和原始响应）
            raw_resp_data = {
                "content": response.content or "",
                "has_tool_calls": response.has_tool_calls,
                "finish_reason": response.finish_reason,
            }
            yield format_sse_event("llm_response", {
                "round": state.iteration_count,
                "content": response.content or "",
                "raw_response": raw_resp_data,
            })

            # 记录每轮 LLM 推理文本和原始响应
            if response.content:
                state.round_llm_contents[state.iteration_count] = response.content
            state.round_llm_raw_responses[state.iteration_count] = raw_resp_data

            # 如果 LLM 返回的是最终答案（不需要调用工具）
            if response.is_final_answer:
                if response.content and response.content.strip():
                    # 检测 LLM 是否在文本中说要使用工具但实际没调用
                    content_lower = response.content.lower()
                    tool_mention_patterns = ["使用", "调用", "工具", "tool", "查询", "搜索", "执行"]
                    if (not state.tool_call_history
                        and state.empty_response_retries < 2
                        and any(p in content_lower for p in tool_mention_patterns)
                        and len(response.content) > 50):
                        state.empty_response_retries += 1
                        messages.append({
                            "role": "user",
                            "content": "你在文本中提到了要使用工具，但没有实际调用。请直接通过 tool_calls 调用需要的工具，而不是在文本中描述。如果你有足够信息回答，请直接给出最终回答。",
                        })
                        continue

                    # 捕获 RLHF 反馈上下文
                    if agent_runtime.feedback_collector:
                        ctx = agent_runtime.feedback_collector.capture_context(
                            session_id=session.session_id,
                            user_query=message,
                            agent_response=response.content,
                            agent_iterations=state.iteration_count,
                            tool_calls=[
                                {
                                    "tool": h["tool_name"],
                                    "arguments": h["arguments"],
                                    "result_summary": h.get("result_summary"),
                                    "error": h.get("error"),
                                    "iteration": h.get("iteration", 0),
                                }
                                for h in state.tool_call_history
                            ],
                            tokens_used=0,
                            latency_ms=(time.monotonic() - start_time) * 1000,
                            model=agent_runtime.settings.llm_model if hasattr(agent_runtime, "settings") else "",
                        )
                        message_id = ctx["message_id"]
                    yield format_sse_event("done", {
                        "response": response.content,
                        "iterations": state.iteration_count,
                        "message_id": message_id,
                        "system_prompt": system_prompt,
                        "rounds": state.build_rounds(),
                        "final_prompt_type": "模型自主判断信息已足够，直接生成回答",
                    })
                    state.is_complete = True
                    state.final_response = response.content
                    # 自动生成会话标题（首次对话时）
                    if not session.title and message:
                        session.title = message[:20] + ("..." if len(message) > 20 else "")
                    # 将用户消息和助手回复追加到会话历史中（含推理过程）
                    from src.agent.state import Message
                    session.messages.append(Message(role="user", content=message))
                    # 构建推理过程数据
                    tool_calls_data = None
                    if state.tool_call_history:
                        tool_calls_data = [
                            {
                                "function": {
                                    "name": h["tool_name"],
                                    "arguments": h["arguments"],
                                },
                                "result_summary": h.get("result_summary"),
                                "error": h.get("error"),
                                "iteration": h.get("iteration", 0),
                                "duration_ms": h.get("duration_ms"),
                            }
                            for h in state.tool_call_history
                        ]
                    rounds_data = state.build_rounds() if state.tool_call_history else None
                    session.messages.append(Message(
                        role="assistant",
                        content=response.content,
                        tool_calls=tool_calls_data,
                        rounds=rounds_data,
                        system_prompt=system_prompt,
                    ))
                    break
                else:
                    # LLM 返回空内容，尝试重试
                    if state.tool_call_history and state.empty_response_retries < 2:
                        state.empty_response_retries += 1
                        messages.append({
                            "role": "user",
                            "content": "Your answer was empty. Please provide a substantive answer based on the information you have gathered.",
                        })
                        continue
                    # LLM 返回错误或空内容，给用户明确提示
                    error_msg = "LLM 返回了空响应"
                    if response.finish_reason == "error":
                        error_msg = "LLM 请求失败，请稍后重试"
                    yield format_sse_event("done", {
                        "response": error_msg,
                        "iterations": state.iteration_count,
                        "message_id": "",
                    })
                    break

            # LLM 既没有返回内容也没有调用工具
            if not response.has_tool_calls and response.content is None:
                if state.tool_call_history and state.empty_response_retries < 2:
                    state.empty_response_retries += 1
                    messages.append({
                        "role": "user",
                        "content": "Please provide a text answer based on the tool results above.",
                    })
                    continue
                error_msg = "LLM 未返回任何内容，请稍后重试"
                if response.finish_reason == "error":
                    error_msg = "LLM 请求失败，请稍后重试"
                yield format_sse_event("done", {
                    "response": error_msg,
                    "iterations": state.iteration_count,
                    "message_id": "",
                })
                break

            # ── 处理工具调用 ──
            # 逐一向客户端发送工具调用事件
            for tc in response.tool_calls:
                yield format_sse_event("tool_call", {
                    "name": tc.name,      # 工具名称
                    "arguments": tc.arguments,  # 工具参数
                })

            # 构建 assistant 消息，包含工具调用信息，追加到消息列表
            messages.append({
                "role": "assistant",
                "content": response.content or "",
                "tool_calls": [
                    {"id": tc.id, "type": "function", "function": {"name": tc.name, "arguments": tc.arguments if isinstance(tc.arguments, str) else json.dumps(tc.arguments, ensure_ascii=False)}}
                    for tc in response.tool_calls
                ],
            })

            # 执行所有工具调用，获取结果
            results = await loop._execute_tools(response.tool_calls, state)

            # 处理每个工具的执行结果
            for tc, result in zip(response.tool_calls, results):
                # 使用上下文管理器格式化观察结果（工具输出）
                observation = loop.context.format_observation(
                    tool_call_id=tc.id,  # 工具调用 ID
                    tool_name=tc.name,  # 工具名称
                    result=result.get("result"),  # 工具执行结果
                    status=result.get("status", "success"),  # 工具执行状态
                    error=result.get("error"),  # 可能的错误信息
                )
                # 将工具返回的消息追加到消息列表
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": observation,
                })

                # 向客户端发送工具结果事件（截取前 200 字符作为摘要）
                yield format_sse_event("tool_result", {
                    "name": tc.name,
                    "status": result.get("status", "success"),
                    "summary": observation,
                })

        # ── 循环结束后保存会话 ──
        await store.asave(session)