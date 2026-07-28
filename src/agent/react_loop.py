"""ReAct 推理循环模块 — Think（思考）→ Act（行动）→ Observe（观察）推理周期。

这是 Agent 的中枢神经系统，所有其他组件都向本模块提供输入或由本模块驱动。
核心流程：
1. Think: LLM 分析当前情况并决定下一步行动
2. Act: 执行 LLM 选择的工具调用
3. Observe: 将工具结果反馈给 LLM，重复上述循环直到产生最终回答
"""

import asyncio
import json
import time
from typing import Any

import structlog

from src.agent.state import AgentState, Message, SessionState
from src.agent.stop_conditions import StopChecker
from src.llm.base import LLMProvider, LLMResponse, ToolCall, build_tool_definitions
from src.memory.context_manager import ContextManager
from src.tools.registry import ToolRegistry

logger = structlog.get_logger(__name__)  # 结构化日志记录器


class ReActLoop:
    """Think（思考）→ Act（行动）→ Observe（观察）推理循环。

    整个 Agent 的核心引擎，负责驱动 LLM 的推理-行动循环：
    - Think: LLM 分析当前语境，决定是调用工具还是给出最终回答
    - Act: 执行工具调用（支持并行执行），记录结果
    - Observe: 将工具执行结果格式化后反馈给 LLM，进入下一轮思考

    循环终止条件：
    1. LLM 认为已经可以给出最终回答
    2. 达到最大迭代次数限制
    3. 超出循环超时时间
    4. LLM 调用异常（尝试合成已有信息）
    """

    def __init__(
        self,
        llm: LLMProvider,
        tool_registry: ToolRegistry,
        context_manager: ContextManager,
        stop_checker: StopChecker,
    ):
        """初始化 ReAct 循环。

        Args:
            llm: LLM 服务提供者，负责推理和决策。
            tool_registry: 工具注册表，管理可用工具的元数据和执行。
            context_manager: 上下文管理器，负责系统提示构建和消息组装。
            stop_checker: 停止条件检查器，判断循环是否应该终止。
        """
        self.llm = llm  # LLM 提供者实例
        self.tools = tool_registry  # 工具注册表实例
        self.context = context_manager  # 上下文管理器实例
        self.stop = stop_checker  # 停止条件检查器实例

    async def run(
        self,
        user_message: str,
        session: SessionState,
    ) -> dict[str, Any]:
        """执行完整的 ReAct 循环处理单次用户请求。

        这是对外的核心接口，一次调用完成从用户输入到最终回答的完整推理过程。

        Args:
            user_message: 用户的自然语言输入。
            session: 持久化会话状态，包含历史消息和累积指标。

        Returns:
            包含以下字段的字典：
            - response: 最终回答文本
            - iterations: 执行的推理迭代次数
            - tool_calls: 工具调用历史列表
            - errors: 错误列表
            - tokens: token 使用统计
        """
        state = AgentState()  # 创建本次推理的可变状态实例
        start_time = time.monotonic()  # 记录循环开始时间，用于超时检查（使用单调时钟避免系统时间调整影响）

        # === 构建系统提示（仅执行一次，整个循环复用） ===
        tool_defs = self.tools.to_openai_format()  # 将工具定义转换为 OpenAI 兼容的 JSON Schema 格式
        system_prompt = self.context.build_system_prompt(
            [t.get("function", t) for t in tool_defs]  # 提取 function 部分（OpenAI 格式嵌套在 function 键下）
        )

        # === 组装初始消息列表 ===
        messages = self.context.assemble_messages(
            system_prompt,      # 系统提示
            session.messages,   # 会话历史消息（多轮对话上下文）
            user_message,       # 当前用户输入
        )

        logger.info("react_loop.start", session_id=session.session_id)  # 记录循环启动日志
        print(f"[TRACE][react_loop] === ReAct循环启动 === | 用户消息={user_message[:80]}")

        # === 主推理循环 ===
        while True:
            # ========== 检查停止条件 ==========
            elapsed = time.monotonic() - start_time  # 计算从循环开始到现在已耗时（秒）
            stop_reason = self.stop.check(state, elapsed)  # 检查三项终止条件
            if stop_reason:
                # 触发终止条件，强制 LLM 基于已收集的信息给出最终回答
                logger.warning("react_loop.forced_stop", reason=stop_reason, iteration=state.iteration_count)
                final = await self._force_final_answer(messages, stop_reason)
                state.is_complete = True
                state.final_response = final
                break  # 退出主循环

            # ========== THINK（思考阶段） ==========
            logger.debug("react_loop.think", iteration=state.iteration_count)  # 记录思考阶段开始
            print(f"[TRACE][react_loop] --- 第{state.iteration_count+1}轮 THINK ---")
            try:
                response = await self.llm.chat(messages, tools=tool_defs)  # 调用 LLM 获取思考结果
            except Exception as e:
                # LLM 调用异常处理
                logger.error("react_loop.llm_error", error=str(e), iteration=state.iteration_count)
                if state.iteration_count == 0:
                    # 第一次迭代就失败，说明 LLM 服务不可达，直接返回错误
                    return {
                        "response": f"Error: Unable to reach the LLM service. {e}",
                        "iterations": 0,
                        "tool_calls": [],
                        "errors": [{"type": "llm_error", "message": str(e)}],
                    }
                # 如果在循环中间 LLM 失败，尝试基于已有信息强制给出回答
                final = await self._force_final_answer(messages, f"LLM error: {e}")
                state.is_complete = True
                state.final_response = final
                break  # 退出主循环

            # 累加本轮 LLM 调用的 token 消耗到会话指标中
            input_tokens = response.usage.get("input_tokens", 0)
            output_tokens = response.usage.get("output_tokens", 0)
            session.add_metrics(
                input_tokens=input_tokens,
                output_tokens=output_tokens,
            )

            # 同步 token 消耗到全局费用追踪器
            try:
                from src.observability.cost_tracker import get_cost_tracker
                tracker = get_cost_tracker()
                tracker.add_usage(
                    session_id=session.session_id,
                    model=self.llm.model if hasattr(self.llm, "model") else "",
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                )
            except Exception:
                pass  # 费用追踪失败不影响主流程
            state.iteration_count += 1  # 迭代计数递增

            # 记录每轮 LLM 推理文本和原始响应
            if response.content:
                state.round_llm_contents[state.iteration_count] = response.content
            state.round_llm_raw_responses[state.iteration_count] = {
                "content": response.content or "",
                "has_tool_calls": response.has_tool_calls,
                "finish_reason": response.finish_reason,
            }

            # ========== DECIDE（决策阶段）：判断是工具调用还是最终回答 ==========
            if response.is_final_answer:
                print(f"[TRACE][react_loop] DECIDE -> 最终回答 | 迭代={state.iteration_count} | 回答长度={len(response.content or '')}")
                if response.content and response.content.strip():
                    # 检测 LLM 是否在文本中说要使用工具但实际没调用（gpt-4o-mini 常见问题）
                    content_lower = response.content.lower()
                    tool_mention_patterns = ["使用", "调用", "工具", "tool", "查询", "搜索", "执行"]
                    if (not state.tool_call_history  # 还没有任何工具调用
                        and state.empty_response_retries < 2  # 重试次数未超限
                        and any(p in content_lower for p in tool_mention_patterns)  # 文本中提到工具
                        and len(response.content) > 50):  # 文本较长，说明是思考过程而非简短回答
                        state.empty_response_retries += 1
                        logger.warning("react_loop.text_only_tool_mention", iteration=state.iteration_count)
                        messages.append({
                            "role": "user",
                            "content": "你在文本中提到了要使用工具，但没有实际调用。请直接通过 tool_calls 调用需要的工具，而不是在文本中描述。如果你有足够信息回答，请直接给出最终回答。",
                        })
                        continue

                    logger.info("react_loop.final_answer", iteration=state.iteration_count)
                    state.is_complete = True
                    state.final_response = response.content
                    break
                else:
                    logger.warning("react_loop.empty_final_answer", iteration=state.iteration_count)
                    if state.tool_call_history and state.empty_response_retries < 2:
                        state.empty_response_retries += 1
                        messages.append({
                            "role": "user",
                            "content": "Your answer was empty. Please provide a substantive answer based on the information you have gathered.",
                        })
                        continue
                    state.is_complete = True
                    state.final_response = "Agent received an empty response from the LLM. Please try again."
                    break

            if not response.has_tool_calls and response.content is None:
                logger.warning("react_loop.empty_response", iteration=state.iteration_count)
                if state.tool_call_history and state.empty_response_retries < 2:
                    state.empty_response_retries += 1
                    messages.append({
                        "role": "user",
                        "content": "Please provide a text answer based on the tool results above.",
                    })
                    continue
                state.is_complete = True
                state.final_response = "Agent received an empty response from the LLM. Please try again."
                break

            # ========== ACT（行动阶段）：执行工具调用 ==========
            logger.info(
                "react_loop.tool_calls",
                iteration=state.iteration_count,
                tools=[tc.name for tc in response.tool_calls],  # 记录本轮调用的工具名称列表
            )
            print(f"[TRACE][react_loop] DECIDE -> 工具调用 | 迭代={state.iteration_count} | 工具={[tc.name for tc in response.tool_calls]}")

            # 将助手的工具调用请求记录到消息列表中（供 LLM 在后续迭代中识别上下文）
            assistant_content = response.content  # LLM 可能在调用工具的同时附带文字说明
            tc_dicts = [
                {"id": tc.id, "type": "function", "function": {"name": tc.name, "arguments": tc.arguments if isinstance(tc.arguments, str) else json.dumps(tc.arguments, ensure_ascii=False)}}
                for tc in response.tool_calls
            ]
            messages.append({
                "role": "assistant",
                "content": assistant_content or "",
                "tool_calls": tc_dicts,
            })

            # 执行工具调用（尽可能并行执行以提升效率）
            results = await self._execute_tools(response.tool_calls, state)
            print(f"[TRACE][react_loop] ACT 工具执行完成 | 工具数={len(results)} | 结果状态={[r.get('status','?') for r in results]}")

            # ========== OBSERVE（观察阶段）：将工具结果反馈给 LLM ==========
            print(f"[TRACE][react_loop] OBSERVE 将工具结果反馈给LLM | 工具数={len(response.tool_calls)}")
            for tc, result in zip(response.tool_calls, results):
                # 对每个工具结果进行格式化处理
                observation = self.context.format_observation(
                    tool_call_id=tc.id,
                    tool_name=tc.name,
                    result=result.get("result"),       # 工具执行结果
                    status=result.get("status", "success"),  # 执行状态（success/error/timeout）
                    error=result.get("error"),          # 错误信息（如有）
                )
                # 将工具结果以 tool 角色的身份添加到消息列表
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": observation,
                })
                state.add_tool_result(tc.id, observation)  # 同时记录到状态中

        # ========== 保存结果并返回 ==========
        # 将用户消息和助手最终回复保存到会话历史（持久化跨轮次）
        session.add_message(Message(role="user", content=user_message))
        if state.final_response:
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
            # 构建推理过程数据，持久化到会话历史
            rounds_data = state.build_rounds() if state.tool_call_history else None
            session.add_message(Message(
                role="assistant",
                content=state.final_response,
                tool_calls=tool_calls_data,
                rounds=rounds_data,
                system_prompt=system_prompt,
            ))

        # 组装返回结果字典
        final_prompt_type = "模型自主判断信息已足够，直接生成回答"
        if not state.is_complete:
            final_prompt_type = "达到最大搜索轮数，系统追加提示词强制生成回答"

        return {
            "response": state.final_response or "Agent was unable to produce a response.",
            "iterations": state.iteration_count,
            "tool_calls": [
                {
                    "tool": h["tool_name"],
                    "arguments": h["arguments"],
                    "result_summary": h.get("result_summary"),
                    "error": h.get("error"),
                    "iteration": h.get("iteration", 0),
                    "duration_ms": h.get("duration_ms"),
                }
                for h in state.tool_call_history
            ],
            "errors": state.errors,
            "tokens": session.metrics,
            "system_prompt": system_prompt,
            "rounds": state.build_rounds(),
            "messages_context": state.build_messages_context(),
            "final_prompt_type": final_prompt_type,
        }

    async def _execute_tools(
        self,
        tool_calls: list[ToolCall],
        state: AgentState,
    ) -> list[dict[str, Any]]:
        """执行工具调用列表，可并行的工具并发执行。

        根据每个工具的 parallelizable 元数据分为两组：
        - 并行工具：通过 asyncio.gather 同时执行
        - 顺序工具：逐个按顺序执行（如浏览器 Agent 需要独占资源）

        Args:
            tool_calls: LLM 返回的工具调用列表。
            state: 当前 Agent 状态，用于重复调用检测。

        Returns:
            工具执行结果列表。
        """
        parallel = []    # 可并行执行的工具调用列表
        sequential = []  # 必须顺序执行的工具调用列表
        for tc in tool_calls:
            tool = self.tools.get(tc.name)  # 从注册表查找工具
            # 默认标记为可并行，除非工具明确声明 parallelizable=False
            if tool and tool.metadata.get("parallelizable", True):
                parallel.append(tc)
            else:
                sequential.append(tc)

        results = []  # 结果收集列表

        # === 并行工具：使用 asyncio.gather 同时执行 ===
        if parallel:
            parallel_results = await asyncio.gather(
                *[self._execute_single_tool(tc, state) for tc in parallel],
                return_exceptions=True,  # 单个工具失败不影响其他工具
            )
            for tc, result in zip(parallel, parallel_results):
                if isinstance(result, Exception):
                    # gather 返回的异常对象，包装为统一的错误格式
                    results.append({
                        "status": "error",
                        "error": str(result),
                        "result": None,
                    })
                else:
                    results.append(result)  # 正常结果追加

        # === 顺序工具：逐个执行，保证执行顺序 ===
        for tc in sequential:
            result = await self._execute_single_tool(tc, state)
            results.append(result)

        return results

    async def _execute_single_tool(
        self,
        tool_call: ToolCall,
        state: AgentState,
    ) -> dict[str, Any]:
        """执行单个工具调用，包含错误处理和重试逻辑。

        执行流程：
        1. 检查是否为重复调用（防无限循环）
        2. 根据工具名查找工具，支持模糊匹配
        3. 带超时和重试机制执行工具

        Args:
            tool_call: LLM 返回的单个工具调用对象。
            state: 当前 Agent 状态。

        Returns:
            包含 status、result、error 的字典。
        """
        tool_name = tool_call.name  # 工具名称
        arguments = tool_call.arguments  # 工具参数

        # === 重复调用检测（防无限循环） ===
        if state.check_duplicate_call(tool_name, arguments):
            # 相同的工具+参数组合已经被调用过，拒绝执行防止 LLM 陷入死循环
            logger.warning("react_loop.duplicate_call", tool=tool_name, args=arguments)
            return {
                "status": "error",
                "error": (
                    f"Tool '{tool_name}' was already called with these exact arguments. "
                    "Try a different approach or different parameters."
                ),
                "result": None,
            }

        # === 查找工具，支持模糊匹配 ===
        tool = self.tools.get(tool_name)  # 精确查找
        if tool is None:
            # 精确查找失败，尝试模糊匹配（如 LLM 生成的名字有细微差异）
            fuzzy = self.tools.fuzzy_find(tool_name)
            if fuzzy:
                tool = fuzzy
                logger.info("react_loop.fuzzy_match", requested=tool_name, matched=tool.name)
            else:
                # 模糊匹配也失败，返回可用工具列表
                available = self.tools.list_names()
                return {
                    "status": "error",
                    "error": f"Tool '{tool_name}' not found. Available tools: {', '.join(available)}",
                    "result": None,
                }

        # === 超时和重试执行 ===
        max_retries = tool.metadata.get("max_retries", 2)    # 从工具元数据获取最大重试次数，默认 2 次
        timeout_ms = tool.metadata.get("timeout_ms", 15000)  # 从工具元数据获取超时时间（毫秒），默认 15 秒
        last_error = None  # 记录最后一次错误信息

        for attempt in range(max_retries + 1):  # 总共执行 max_retries+1 次（初始 + 重试）
            try:
                # asyncio.wait_for 设置超时保护
                exec_start = time.monotonic()
                result = await asyncio.wait_for(
                    tool.execute(**arguments),
                    timeout=timeout_ms / 1000,  # 将毫秒转换为秒
                )
                duration_ms = int((time.monotonic() - exec_start) * 1000)
                # 执行成功，记录到工具调用历史中
                state.record_tool_call(tool_name, arguments, result, duration_ms=duration_ms)
                return {"status": "success", "result": result, "tool_name": tool_name, "duration_ms": duration_ms}
            except asyncio.TimeoutError:
                # 超时异常处理
                last_error = f"Tool '{tool_name}' timed out after {timeout_ms}ms"
                logger.warning("tool.timeout", tool=tool_name, attempt=attempt + 1)
                if attempt < max_retries:
                    # 还有重试机会，线性退避后重试
                    await asyncio.sleep(1 * (attempt + 1))  # 退避时间与尝试次数成正比：1s, 2s, 3s...
            except Exception as e:
                # 其他异常处理
                last_error = str(e)
                logger.error("tool.error", tool=tool_name, error=last_error, attempt=attempt + 1)
                if attempt < max_retries:
                    # 还有重试机会，线性退避后重试
                    await asyncio.sleep(1 * (attempt + 1))

        # 所有重试都失败，记录错误信息
        state.record_tool_call(tool_name, arguments, None, error=last_error, duration_ms=0)
        state.errors.append({
            "tool": tool_name,
            "arguments": arguments,
            "error": last_error,
        })
        return {"status": "error", "error": last_error, "result": None, "duration_ms": 0}

    async def _force_final_answer(
        self,
        messages: list[dict[str, Any]],
        reason: str,
    ) -> str:
        """强制 LLM 基于已收集的信息给出最终回答。

        当循环被强制终止时（超时、达到最大迭代等），
        在已有消息列表后追加一个提示，要求 LLM 综合已有信息给出最佳回答。

        Args:
            messages: 当前完整的消息列表（包含所有历史上下文）。
            reason: 循环被停止的原因描述。

        Returns:
            LLM 强制生成的最终回答文本。
        """
        force_prompt = (
            f"You have gathered the information above. "
            f"The reasoning loop was stopped because: {reason}. "
            "Please provide the best answer you can with what you have."
        )
        messages.append({"role": "user", "content": force_prompt})  # 追加强制回答提示到消息列表
        try:
            # 不带工具定义调用 LLM，确保只生成文本回答
            response = await self.llm.chat(messages, tools=None)
            return response.content or "Unable to produce a response."
        except Exception:
            # 即使强制回答也失败，返回通用错误消息
            return f"The agent's reasoning was interrupted ({reason}). Please try rephrasing your question."
