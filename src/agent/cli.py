"""CLI 命令行入口模块。

提供 AI Agent 的命令行交互界面，支持两种模式：
- 单次查询模式：aiagent "你的问题"
- 交互式 REPL 模式：aiagent（无参数启动）

用法：
    aiagent                    # 交互式对话模式
    aiagent "你的问题"          # 单次查询模式
    python -m src.agent.cli    # 直接以模块方式运行
"""

import asyncio
import sys

from src.agent.runtime import AgentRuntime
from src.config.settings import init_settings
from src.observability.logger import setup_logging


async def run_single_query(question: str) -> None:
    """处理单次查询并打印响应结果。

    Args:
        question: 用户输入的查询问题文本。
    """
    runtime = AgentRuntime()  # 创建 Agent 运行时实例
    result = await runtime.chat(question)  # 执行聊天查询
    print()
    print("=" * 60)  # 分隔线
    print(result["response"])  # 打印 Agent 的回复
    print("=" * 60)
    # 如果执行过程中使用了工具，列出工具调用详情
    if result.get("tool_calls"):
        print(f"\nTools used: {len(result['tool_calls'])}")  # 工具调用次数
        for tc in result["tool_calls"]:
            print(f"  - {tc['tool']}({tc['arguments']})")  # 每个工具的调用信息
    print(f"Iterations: {result['iterations']}")  # 推理迭代次数
    # 如果有错误，显示错误数量
    if result.get("errors"):
        print(f"Errors: {len(result['errors'])}")


async def run_interactive() -> None:
    """以交互式 REPL 模式运行 Agent。

    支持以下特殊命令：
    - exit / quit：退出程序
    - /tools：查看可用工具列表
    - /new：开始新会话（清除上下文）
    """
    runtime = AgentRuntime()  # 创建 Agent 运行时实例
    session_id = None  # 初始会话 id，为 None 时每次自动创建新会话

    # === 打印欢迎信息 ===
    print("=" * 60)
    print("  Enterprise AI Agent — Interactive Mode")
    print(f"  Model: {runtime.settings.llm_model}")  # 当前使用的 LLM 模型
    print(f"  Tools: {', '.join(t['name'] for t in runtime.list_tools())}")  # 已注册的工具列表
    print("  Type 'exit' or 'quit' to stop.")
    print("  Type '/tools' to see available tools.")
    print("  Type '/new' to start a new session.")
    print("=" * 60)
    print()

    # === 主交互循环 ===
    while True:
        try:
            user_input = input("You: ").strip()  # 获取用户输入并去除前后空白
        except (EOFError, KeyboardInterrupt):
            # Ctrl+D（EOF）或 Ctrl+C（中断）时友好退出
            print("\nGoodbye!")
            break

        if not user_input:
            continue  # 空输入跳过，继续等待

        # 退出命令检查
        if user_input.lower() in ("exit", "quit"):
            print("Goodbye!")
            break

        # 查看可用工具命令
        if user_input == "/tools":
            for tool in runtime.list_tools():
                print(f"  {tool['name']}: {tool['description']}")  # 显示工具名称和描述
            continue  # 不执行 LLM 调用，直接继续循环

        # 新建会话命令：清除 session_id 以创建新会话
        if user_input == "/new":
            session_id = None
            print("Started new session.")
            continue  # 不执行 LLM 调用，直接继续循环

        # 正常对话：将用户输入发送给 Agent 并获取回复
        print("Agent: ", end="", flush=True)  # 打印提示符后不换行，立即刷新输出
        try:
            result = await runtime.chat(user_input, session_id=session_id)  # 执行聊天查询
            session_id = result["session_id"]  # 保存返回的会话 id，用于后续多轮对话
            print(result["response"])  # 打印 Agent 的回复文本
            # 如果使用了工具，显示统计信息
            if result.get("tool_calls"):
                print(f"\n  [{len(result['tool_calls'])} tool(s) used, {result['iterations']} iteration(s)]")
            print()
        except Exception as e:
            # 捕获 Agent 执行过程中的异常并显示
            print(f"\nError: {e}\n")


def main() -> None:
    """程序入口函数。

    根据命令行参数决定运行模式：
    - 有参数时：单次查询模式
    - 无参数时：交互式 REPL 模式
    """
    init_settings()  # 初始化配置（加载环境变量和配置文件）
    setup_logging()  # 初始化日志系统

    if len(sys.argv) > 1:
        # 命令行带有参数，将参数拼接为问题文本，执行单次查询
        question = " ".join(sys.argv[1:])
        print(f"Question: {question}")
        asyncio.run(run_single_query(question))  # 运行异步单次查询函数
    else:
        # 无参数时进入交互式对话模式
        asyncio.run(run_interactive())


# 当直接运行此文件时（python cli.py），执行 main() 入口
if __name__ == "__main__":
    main()
