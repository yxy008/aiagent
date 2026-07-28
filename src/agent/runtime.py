"""Agent 运行时模块 — 组装所有组件并提供对外 API。

本模块是 Agent 的顶级入口，负责：
1. 初始化基础设施（会话存储、向量存储、审计存储）
2. 创建并连接 LLM 提供者、工具注册表、上下文管理器
3. 组装 ReAct 推理循环
4. 集成 MCP 客户端连接远程 RAG 知识库服务
5. 提供 chat() 等高层 API 供外部调用
"""

import asyncio
import concurrent.futures
import os
from pathlib import Path
from typing import Any

import structlog

from src.agent.react_loop import ReActLoop
from src.agent.state import Message, SessionState
from src.agent.stop_conditions import StopChecker
from src.agent.dispatcher import ParallelDispatcher
from src.config.settings import Settings, get_settings
from src.llm.base import LLMProvider
from src.llm.factory import create_provider
from src.memory.context_manager import ContextManager
from src.memory.session_store import SessionStore, init_session_backend
from src.memory.session_stores.redis_store import RedisSessionStore
from src.memory.session_stores.memory_store import InMemorySessionStore
from src.memory.long_term import init_vector_store
from src.memory.vector_stores.milvus_store import MilvusVectorStore
from src.memory.vector_stores.chroma_store import ChromaVectorStore
from src.memory.vector_stores.memory_store import InMemoryVectorStore
from src.observability.audit import init_audit_backend
from src.observability.audit_stores.postgres_store import PostgresAuditStore
from src.observability.audit_stores.file_store import FileAuditStore
from src.rlhf.collector import FeedbackCollector
from src.rlhf.stores.memory_store import InMemoryRLHFStore
from src.rlhf.types import Rating, RatingType
from src.tools.registry import ToolRegistry
from src.tools.tool_config import (
    BUILTIN_TOOLS,
    init_tool_config_from_yaml,
    load_tool_config,
    save_tool_config,
    get_available_tools,
)
from src.tools.calculator.calculator import calculator_tool
from src.tools.search.web_search import web_search_tool, init_search_provider
from src.tools.weather.weather import weather_tool
from src.tools.stocks.stocks import stocks_tool
from src.tools.browser.browser_agent import browser_tool
from src.tools.url_fetcher.url_fetcher import url_fetcher_tool
from src.tools.summarizer.summarizer import summarizer_tool
from src.tools.json_extractor.json_extractor import json_extractor_tool
from src.tools.comparison_engine.comparison_engine import comparison_engine_tool
from src.tools.text_analyzer.text_analyzer import text_analyzer_tool
from src.tools.consensus_checker.consensus_checker import consensus_checker_tool
from src.tools.reasoning_validator.reasoning_validator import reasoning_validator_tool
from src.tools.unit_converter.unit_converter import unit_converter_tool
from src.tools.date_calculator.date_calculator import date_calculator_tool
from src.tools.translator.translator import translator_tool
from src.tools.database.db_tools import (
    DatabaseEngine,
    db_schema_tool,
    db_search_tool,
    db_query_tool,
)
from src.tools.enterprise.enterprise_tools import (
    enterprise_systems_tool,
    enterprise_call_tool,
)
from src.tools.log.log_tools import (
    log_search_tool,
    log_summary_tool,
)
from src.tools.code.code_tools import (
    code_search_tool,
    code_read_tool,
    code_list_tool,
)
from src.tools.file.file_tools import (
    file_read_tool,
    file_write_tool,
)

logger = structlog.get_logger(__name__)


def _run_async(coro):
    """安全运行异步协程，兼容已运行事件循环的场景。

    在同步上下文中直接使用 asyncio.run()，
    在已运行的事件循环中使用 ThreadPoolExecutor + 新事件循环避免死锁。

    参数:
        coro: 异步协程对象

    返回:
        协程的返回值
    """
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                return pool.submit(asyncio.run, coro).result(timeout=10)
        else:
            return asyncio.run(coro)
    except RuntimeError:
        return asyncio.run(coro)


class AgentRuntime:
    """Agent 运行时 — 所有组件的主入口和协调器。

    职责：
    - 根据配置初始化可插拔的基础设施后端（会话存储、向量存储、审计存储）
    - 创建 LLM 提供者实例
    - 注册内置工具
    - 初始化 RLHF 反馈收集器和评估追踪器
    - 组装并管理 ReAct 推理循环
    - 提供 chat() / chat_with_history() / chat_multimodal() 等高级 API
    """

    def __init__(self, settings: Settings | None = None):
        """初始化 Agent 运行时。

        Args:
            settings: 配置对象。如果为 None，则从环境变量和配置文件加载默认设置。
        """
        self.settings = settings or get_settings()  # 获取配置，优先使用传入的，否则加载默认配置

        # ========== MCP 客户端（RAG 知识库远程调用） ==========
        self._mcp_client = None
        self._mcp_manager = None
        self._db_engine: DatabaseEngine | None = None
        self.guard_pipeline = None

        # ========== 基础设施初始化 ==========
        # 初始化可插拔的存储后端（会话缓存、长期记忆向量库、审计日志）
        self._init_infrastructure()

        # ========== RLHF 反馈收集器 ==========
        # 用于收集用户反馈（点赞、星级评分等），支持模型强化学习优化
        self._init_rlhf()

        self._init_safety()

        self._init_eval()

        # ========== LLM 提供者 ==========
        # 根据配置创建 LLM 实例（支持 OpenAI、Anthropic、本地模型等）
        self.llm: LLMProvider = create_provider(self.settings)
        logger.info("agent.llm_initialized", provider=self.settings.llm_provider, model=self.settings.llm_model)

        # ========== 会话存储 ==========
        # 使用可插拔后端（内存/Redis）的会话管理器
        self.session_store = SessionStore()

        # ========== 工具注册表 ==========
        # 创建工具注册表并注册所有内置工具
        self.tool_registry = ToolRegistry()
        self._tool_config = init_tool_config_from_yaml(self.settings)
        self._tool_instances = self._build_tool_instances()
        self._register_default_tools()

        # ========== MCP RAG 知识库集成 ==========
        # 启动 RAG MCP 子进程，将远程知识库工具注册到本地工具系统
        self._init_mcp_rag()

        # ========== 上下文管理器 ==========
        # 负责系统提示构建、消息组装和上下文长度管理
        self.context_manager = ContextManager(
            max_input_tokens=self.settings.get("memory.context.max_input_tokens", 100000),
        )

        # ========== 停止条件检查器 ==========
        # 控制推理循环的终止条件
        self.stop_checker = StopChecker(
            max_iterations=self.settings.max_iterations,        # 最大迭代次数
            loop_timeout_seconds=self.settings.loop_timeout,    # 超时时间（秒）
        )

        # ========== 核心推理循环 ==========
        # 将所有组件注入 ReActLoop，形成完整的 Agent 推理引擎
        self.react_loop = ReActLoop(
            llm=self.llm,
            tool_registry=self.tool_registry,
            context_manager=self.context_manager,
            stop_checker=self.stop_checker,
        )

        logger.info("agent.runtime_ready", tools=self.tool_registry.tool_count)  # 记录启动完成
        print(f"[TRACE][runtime] AgentRuntime 初始化完成 | LLM={self.settings.llm_provider}/{self.settings.llm_model} | 工具数={self.tool_registry.tool_count}")

    def _init_infrastructure(self) -> None:
        """根据配置初始化可插拔的基础设施后端。

        支持三种后端类型：
        1. 会话存储后端：MySQL（固定）、Redis（分布式）或内存（单机）
        2. 向量存储后端：Milvus、ChromaDB 或内存（用于长期记忆）
        3. 审计存储后端：PostgreSQL 或本地文件
        每种后端初始化失败时自动回退到内存/文件方案，确保 Agent 始终可用。
        """
        from src.memory.session_stores.database_store import MySQLSessionStore

        # ========== 会话存储后端 ==========
        session_store_type = self.settings.get("memory.short_term.store", "mysql")
        if session_store_type == "redis":
            redis_url = self.settings.get("memory.short_term.redis_url", "redis://localhost:6379/0")
            ttl = self.settings.get("memory.short_term.session_ttl_seconds", 3600)
            prefix = self.settings.get("memory.short_term.redis_prefix", "aiagent:session:")
            try:
                backend = RedisSessionStore(redis_url=redis_url, key_prefix=prefix, default_ttl=ttl)
                _run_async(backend.initialize())
                init_session_backend(backend)
                logger.info("infra.session_store", backend="redis", url=redis_url)
            except Exception as e:
                logger.warning("infra.session_store_fallback", error=str(e), fallback="memory")
                init_session_backend(InMemorySessionStore())
        else:
            mysql_backend = MySQLSessionStore(
                host=self.settings.get("tools.database.mysql_host", "localhost"),
                port=self.settings.get("tools.database.mysql_port", 3306),
                user=self.settings.get("tools.database.mysql_user", "root"),
                password=self.settings.get("tools.database.mysql_password", ""),
                database=self.settings.get("tools.database.mysql_database", "aiagent"),
            )
            init_session_backend(mysql_backend)
            logger.info("infra.session_store", backend="mysql", mode="lazy_init")

        # ========== 向量存储后端（长期记忆） ==========
        vector_store_type = self.settings.get("memory.long_term.store", "memory")  # 读取配置，默认内存
        if vector_store_type == "milvus":
            # Milvus：高性能向量数据库，适合大规模生产环境
            host = self.settings.get("memory.long_term.milvus_host", "localhost")
            port = self.settings.get("memory.long_term.milvus_port", 19530)
            dim = self.settings.get("memory.long_term.milvus_dimension", 1536)  # 向量维度（与 embedding 模型匹配）
            store = MilvusVectorStore(host=host, port=port, default_dimension=dim)
            _run_async(store.initialize())
            init_vector_store(store)
            logger.info("infra.vector_store", backend="milvus", host=host, port=port)
        elif vector_store_type == "chromadb":
            store = ChromaVectorStore()
            _run_async(store.initialize())
            init_vector_store(store)
            logger.info("infra.vector_store", backend="chromadb")
        else:
            init_vector_store(InMemoryVectorStore())

        # ========== 审计存储后端 ==========
        audit_store_type = self.settings.get("observability.audit.store", "file")
        if audit_store_type == "postgres":
            url = self.settings.get("observability.audit.postgres_url",
                                    "postgresql+asyncpg://postgres:postgres@localhost:5432/aiagent")
            table = self.settings.get("observability.audit.audit_table", "audit_events")
            try:
                backend = PostgresAuditStore(postgres_url=url, table=table)
                _run_async(backend.initialize())
                init_audit_backend(backend)
                logger.info("infra.audit_store", backend="postgres")
            except Exception as e:
                logger.warning("infra.audit_store_fallback", error=str(e), fallback="file")
                init_audit_backend(FileAuditStore())
        else:
            init_audit_backend(FileAuditStore())

    def _init_safety(self) -> None:
        """初始化安全护栏管道。

        根据配置加载输入守卫和输出守卫，组成检查管道。
        在 chat() 流程中自动调用 check_input/check_output。
        """
        input_enabled = self.settings.get("safety.input_guard.enabled", False)
        output_enabled = self.settings.get("safety.output_guard.enabled", False)

        if not input_enabled and not output_enabled:
            logger.info("agent.safety_disabled")
            return

        try:
            from src.safety.pipeline import GuardPipeline

            pipeline = GuardPipeline()

            if input_enabled:
                from src.safety.input_guards import PromptInjectionGuard, PIIInputGuard, KeywordBlocklistGuard

                if self.settings.get("safety.input_guard.prompt_injection_check", True):
                    pipeline.input_guards.append(PromptInjectionGuard())
                if self.settings.get("safety.input_guard.pii_scanner", True):
                    from src.safety.types import Action
                    action = Action.REDACT
                    pipeline.input_guards.append(PIIInputGuard(action=action))
                if self.settings.get("safety.input_guard.keyword_blocklist", False):
                    blocklist = self.settings.get("safety.input_guard.blocklist", [])
                    pipeline.input_guards.append(KeywordBlocklistGuard(blocklist=blocklist))

            if output_enabled:
                from src.safety.output_guards import PromptLeakGuard, ToxicityGuard, HallucinatedPIIGuard

                if self.settings.get("safety.output_guard.prompt_leak_check", True):
                    pipeline.output_guards.append(PromptLeakGuard())
                if self.settings.get("safety.output_guard.toxicity_check", True):
                    pipeline.output_guards.append(ToxicityGuard())

            self.guard_pipeline = pipeline
            logger.info(
                "agent.safety_ready",
                input_guards=len(pipeline.input_guards),
                output_guards=len(pipeline.output_guards),
            )
        except Exception as e:
            logger.warning("agent.safety_init_failed", error=str(e))
            self.guard_pipeline = None

    def _init_rlhf(self) -> None:
        """初始化 RLHF（基于人类反馈的强化学习）反馈收集器。

        用于收集用户对 Agent 回答的满意度反馈，支持：
        - 点赞/点踩
        - 星级评分
        - 配对比较
        如果配置中禁用 RLHF，则跳过初始化。
        """
        rlhf_enabled = self.settings.get("rlhf.enabled", True)  # 读取 RLHF 开关
        if rlhf_enabled:
            store = InMemoryRLHFStore()  # 使用内存存储反馈数据
            self.feedback_collector = FeedbackCollector(store)
            logger.info("rlhf.collector_ready")
        else:
            self.feedback_collector = None  # 禁用时反馈相关方法将返回 None

    def _init_eval(self) -> None:
        """初始化评估追踪上报器（AgentScope SDK）。

        用于将 Agent 执行过程数据上报到评估平台，支持：
        - 追踪每次对话的执行过程
        - 统计工具使用频率
        - 分析 LLM 推理质量
        如果配置中禁用评估，则跳过初始化。
        """
        eval_enabled = self.settings.get("eval.enabled", False)  # 读取评估开关
        if eval_enabled:
            import asyncio
            from src.eval.trace_reporter import init_trace_reporter, get_trace_reporter
            # 从配置读取评估服务连接信息
            endpoint = self.settings.get("eval.trace_endpoint", "http://localhost:8000/api/v1/sdk/traces")
            api_key = self.settings.get("eval.api_key", "")
            project_id = self.settings.get("eval.project_id", "")
            agent_id = self.settings.get("eval.agent_id", "")
            init_trace_reporter(endpoint=endpoint, api_key=api_key, project_id=project_id, agent_id=agent_id)
            asyncio.run(get_trace_reporter())  # 预热连接
            logger.info("eval.trace_reporter_initialized")
        else:
            self.trace_reporter = None  # 禁用时追踪上报器为空

    def _build_tool_instances(self) -> dict[str, Any]:
        """构建所有内置工具实例的映射表。

        将工具名与对应的 ToolDefinition 实例关联，
        用于后续动态注册/注销操作。

        Returns:
            工具名 -> ToolDefinition 实例的字典
        """
        instances: dict[str, Any] = {}
        available = get_available_tools(self.settings)

        if available.get("calculator"):
            instances["calculator"] = calculator_tool
        if available.get("web_search"):
            init_search_provider(self.settings.get("tools.web_search.provider", "tavily"))
            instances["web_search"] = web_search_tool
        if available.get("weather"):
            instances["weather"] = weather_tool
        if available.get("stocks"):
            instances["stocks"] = stocks_tool
        if available.get("browser"):
            instances["browser"] = browser_tool
        if available.get("url_fetcher"):
            instances["url_fetcher"] = url_fetcher_tool
        if available.get("summarizer"):
            instances["summarizer"] = summarizer_tool
        if available.get("json_extractor"):
            instances["json_extractor"] = json_extractor_tool
        if available.get("comparison_engine"):
            instances["comparison_engine"] = comparison_engine_tool
        if available.get("text_analyzer"):
            instances["text_analyzer"] = text_analyzer_tool
        if available.get("consensus_checker"):
            instances["consensus_checker"] = consensus_checker_tool
        if available.get("reasoning_validator"):
            instances["reasoning_validator"] = reasoning_validator_tool
        if available.get("unit_converter"):
            instances["unit_converter"] = unit_converter_tool
        if available.get("date_calculator"):
            instances["date_calculator"] = date_calculator_tool
        if available.get("translator"):
            instances["translator"] = translator_tool
        if available.get("db_schema"):
            self._init_database()
            instances["db_schema"] = db_schema_tool
            instances["db_search"] = db_search_tool
            instances["db_query"] = db_query_tool
        if available.get("enterprise_systems"):
            instances["enterprise_systems"] = enterprise_systems_tool
            instances["enterprise_call"] = enterprise_call_tool
        if available.get("log_search"):
            instances["log_search"] = log_search_tool
            instances["log_summary"] = log_summary_tool
        if available.get("code_search"):
            instances["code_search"] = code_search_tool
            instances["code_read"] = code_read_tool
            instances["code_list"] = code_list_tool
        if available.get("file_read"):
            instances["file_read"] = file_read_tool
            instances["file_write"] = file_write_tool

        return instances

    def _register_default_tools(self) -> None:
        """根据 tool_config.json 注册所有启用的工具。

        只注册 available=True 且 enabled=True 的工具。
        """
        available = get_available_tools(self.settings)

        for tool_name, tool_instance in self._tool_instances.items():
            is_available = available.get(tool_name, False)
            is_enabled = self._tool_config.get(tool_name, True)
            if is_available and is_enabled:
                try:
                    self.tool_registry.register(tool_instance)
                except ValueError:
                    pass

        logger.info("agent.runtime_ready", tools=self.tool_registry.tool_count)

    def _init_database(self) -> None:
        """初始化数据库连接池。

        根据配置连接 MySQL 或 PostgreSQL 数据库。
        连接失败时记录警告但不中断 Agent 启动，数据库工具在调用时会返回错误。
        """
        backend = self.settings.get("tools.database.backend", "mysql")
        try:
            self._db_engine = DatabaseEngine()
            if backend == "postgresql":
                _run_async(self._db_engine.connect(
                    backend="postgresql",
                    host=self.settings.get("tools.database.pg_host", "localhost"),
                    port=self.settings.get("tools.database.pg_port", 5432),
                    user=self.settings.get("tools.database.pg_user", "postgres"),
                    password=self.settings.get("tools.database.pg_password", ""),
                    database=self.settings.get("tools.database.pg_database", "aiagent"),
                ))
            else:
                _run_async(self._db_engine.connect(
                    backend="mysql",
                    host=self.settings.get("tools.database.mysql_host", "localhost"),
                    port=self.settings.get("tools.database.mysql_port", 3306),
                    user=self.settings.get("tools.database.mysql_user", "root"),
                    password=self.settings.get("tools.database.mysql_password", ""),
                    db=self.settings.get("tools.database.mysql_database", "aiagent"),
                ))
            logger.info("agent.database_connected", backend=backend)
        except Exception as e:
            logger.warning("agent.database_connection_failed", backend=backend, error=str(e))
            self._db_engine = None

    def _init_mcp_rag(self) -> None:
        """初始化 MCP 管理器和 RAG 知识库连接。

        1. 创建 MCPServerManager 实例
        2. 加载已保存的 MCP 服务器配置
        3. 如果 RAG MCP 启用，将其作为默认服务器添加
        4. 自动连接所有 enabled 的服务器
        """
        try:
            from src.mcp.integration.server_manager import MCPServerManager

            self._mcp_manager = MCPServerManager(tool_registry=self.tool_registry)
            self._mcp_manager.load_config()
            logger.info("agent.mcp_manager_ready")
        except Exception as e:
            logger.warning("agent.mcp_manager_init_failed", error=str(e))
            self._mcp_manager = None

        if not self.settings.get("tools.rag_mcp.enabled", True):
            logger.info("agent.mcp_rag_disabled")
            return

        try:
            from src.mcp.client.client import MCPClient
            from src.mcp.client.transports.stdio import StdioClientTransport
            from src.mcp.integration.tool_bridge import register_mcp_tools

            server_script = self.settings.get("tools.rag_mcp.server_script", "")
            if not server_script:
                project_root = Path(__file__).parent.parent.parent.parent
                server_script = str(project_root / "agent1" / "rag_system" / "mcp_server.py")

            if not os.path.exists(server_script):
                logger.warning("agent.mcp_rag_script_not_found", path=server_script)
                return

            namespace = self.settings.get("tools.rag_mcp.namespace", "rag")

            async def _connect_and_register() -> None:
                transport = StdioClientTransport(
                    command=self.settings.get("tools.rag_mcp.python_path", "python"),
                    args=[server_script],
                )
                self._mcp_client = MCPClient(transport)
                await self._mcp_client.connect()
                registered = await register_mcp_tools(
                    self._mcp_client,
                    self.tool_registry,
                    namespace=namespace,
                )
                logger.info("agent.mcp_rag_connected", tools=registered)

            asyncio.run(_connect_and_register())
        except Exception as e:
            logger.warning("agent.mcp_rag_failed", error=str(e))
            self._mcp_client = None

    @property
    def mcp_manager(self):
        """获取 MCP 服务器管理器实例。"""
        return self._mcp_manager

    def register_tool(self, tool: Any) -> None:
        """运行时动态注册自定义工具。

        Args:
            tool: 符合工具接口的实例（需具有 name、description、parameters、execute 等属性）。
        """
        self.tool_registry.register(tool)

    def toggle_tool(self, tool_name: str, enabled: bool) -> bool:
        """运行时动态启用或禁用工具。

        启用: 将工具注册到 ToolRegistry
        禁用: 将工具从 ToolRegistry 注销

        Args:
            tool_name: 工具名称
            enabled: True 启用，False 禁用

        Returns:
            True 操作成功，False 工具不可用或不存在
        """
        available = get_available_tools(self.settings)
        if not available.get(tool_name, False):
            logger.warning("agent.toggle_tool_unavailable", tool=tool_name)
            return False

        if tool_name not in self._tool_instances:
            logger.warning("agent.toggle_tool_not_found", tool=tool_name)
            return False

        if enabled:
            tool_instance = self._tool_instances[tool_name]
            try:
                self.tool_registry.register(tool_instance)
                logger.info("agent.tool_enabled", tool=tool_name)
            except ValueError:
                pass
        else:
            self.tool_registry.unregister(tool_name)
            logger.info("agent.tool_disabled", tool=tool_name)

        self._tool_config[tool_name] = enabled
        save_tool_config(self._tool_config)
        return True

    def get_tool_config_info(self) -> list[dict[str, Any]]:
        """获取所有工具的配置信息（含 available 和 enabled 状态）。

        Returns:
            工具配置信息列表
        """
        available = get_available_tools(self.settings)
        result = []
        for tool_name in BUILTIN_TOOLS:
            tool_instance = self._tool_instances.get(tool_name)
            is_available = available.get(tool_name, False)
            is_enabled = self._tool_config.get(tool_name, True)
            info: dict[str, Any] = {
                "name": tool_name,
                "enabled": is_available and is_enabled,
                "available": is_available,
            }
            if tool_instance:
                info["display_name"] = tool_instance.metadata.get("display_name", "") or tool_name
                info["description_zh"] = tool_instance.metadata.get("description_zh", "") or tool_instance.description
                info["category_zh"] = tool_instance.metadata.get("category_zh", "") or tool_instance.metadata.get("category", "unknown")
            result.append(info)
        return result

    async def chat(
        self,
        user_message: str,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        """处理用户消息并返回 Agent 回复。

        这是 Agent 最高频使用的主 API，完成一次完整的推理-行动循环。

        Args:
            user_message: 用户的自然语言输入。
            session_id: 可选的会话 id。传入已有 id 可延续之前的多轮对话上下文。
                       为 None 时自动创建新会话。

        Returns:
            包含以下字段的字典：
            - response: Agent 的最终回答文本
            - session_id: 会话 id（用于后续多轮对话）
            - message_id: 消息 id（用于 RLHF 反馈评分）
            - iterations: 推理循环执行次数
            - tool_calls: 使用的工具列表
            - tokens: token 消耗统计
            - errors: 错误列表
        """
        # 获取或创建会话（传入 session_id 则获取已有会话，否则新建）
        session = await self.session_store.aget_or_create(session_id)
        print(f"[TRACE][runtime] chat() 入口 | 用户消息={user_message[:80]} | session_id={session.session_id}")

        if self.guard_pipeline:
            input_result = await self.guard_pipeline.check_input(user_message)
            if not input_result.passed:
                logger.warning("agent.input_blocked", reason=input_result.reason)
                return {
                    "response": f"输入被安全护栏拦截: {input_result.reason}",
                    "session_id": session.session_id,
                    "message_id": "",
                    "iterations": 0,
                    "tool_calls": [],
                    "tokens": {},
                    "errors": [f"input_guard: {input_result.reason}"],
                }
            if input_result.sanitized:
                user_message = input_result.sanitized

        if not session.title and user_message:
            session.title = user_message[:20] + ("..." if len(user_message) > 20 else "")

        # 执行 ReAct 推理循环
        result = await self.react_loop.run(user_message, session)
        print(f"[TRACE][runtime] chat() ReAct完成 | 迭代={result.get('iterations',0)} | 工具调用={len(result.get('tool_calls',[]))} | 回答长度={len(result.get('response',''))}")

        if self.guard_pipeline and result.get("response"):
            output_result = await self.guard_pipeline.check_output(result["response"])
            if not output_result.passed:
                logger.warning("agent.output_blocked", reason=output_result.reason)
                result["response"] = f"[输出被安全护栏拦截] {output_result.reason}"
                result["errors"] = result.get("errors", []) + [f"output_guard: {output_result.reason}"]
            elif output_result.sanitized:
                result["response"] = output_result.sanitized

        await self.session_store.asave(session)

        # ===== 自动捕获上下文用于 RLHF 反馈 =====
        message_id = ""
        if self.feedback_collector:
            ctx = self.feedback_collector.capture_context(
                session_id=session.session_id,
                user_query=user_message,
                agent_response=result.get("response", ""),
                agent_iterations=result.get("iterations", 0),
                tool_calls=result.get("tool_calls", []),
                tokens_used=result.get("tokens", {}).get("total", 0),
                latency_ms=result.get("latency_ms", 0.0),
                model=self.settings.llm_model,
            )
            message_id = ctx["message_id"]

        if message_id:
            for msg in reversed(session.messages):
                if msg.role == "assistant" and msg.message_id is None:
                    msg.message_id = message_id
                    break
            await self.session_store.asave(session)

        # 将 session_id 和 message_id 附加到结果中
        result["session_id"] = session.session_id
        result["message_id"] = message_id
        return result

    async def chat_with_history(
        self,
        user_message: str,
        history: list[dict[str, str]] | None = None,
    ) -> dict[str, Any]:
        """处理带有显式对话历史的消息。

        与 chat() 的区别：不依赖 session_id 获取历史，而是由调用方直接传入历史消息。

        Args:
            user_message: 用户当前问题。
            history: 历史对话列表，每项为 {"role": "user"|"assistant", "content": str}。
                    为 None 时使用空历史。

        Returns:
            与 chat() 相同格式的结果字典。
        """
        # 创建临时会话（不使用持久化存储）
        session = SessionState()
        if history:
            # 将传入的历史消息转换为 Message 对象并加入会话
            for msg in history:
                session.messages.append(
                    Message(role=msg["role"], content=msg["content"])
                )

        result = await self.react_loop.run(user_message, session)
        result["session_id"] = session.session_id  # 返回临时会话 id
        return result

    def get_session(self, session_id: str) -> SessionState | None:
        """获取指定 id 的会话状态。

        Args:
            session_id: 会话 id。

        Returns:
            会话对象，如果不存在则返回 None。
        """
        return self.session_store.get(session_id)

    def list_tools(self) -> list[dict[str, Any]]:
        """获取所有注册工具的元数据列表。

        Returns:
            工具信息列表，每项包含 name、description、parameters、category。
        """
        return [
            {
                "name": t.name,
                "description": t.description,
                "display_name": t.metadata.get("display_name", "") or t.name,
                "description_zh": t.metadata.get("description_zh", "") or t.description,
                "category": t.metadata.get("category", "unknown"),
                "category_zh": t.metadata.get("category_zh", "") or t.metadata.get("category", "unknown"),
                "parameters": t.parameters,
            }
            for t in self.tool_registry.get_all()
        ]

    # ═══════════════════════════════════════════════════════════════
    # RLHF（基于人类反馈的强化学习）相关方法
    # ═══════════════════════════════════════════════════════════════

    async def rate_response(
        self,
        message_id: str,
        rating_type: str = "thumbs",
        score: float | None = None,
        comment: str = "",
        preferred_index: int | None = None,
    ) -> dict[str, Any] | None:
        """对 Agent 的某次回答进行评分。

        支持三种评分方式：
        - thumbs: 点赞/点踩（二进制反馈）
        - stars: 星级评分（1-5 星）
        - pairwise: 配对比较（在多版本回答中选择更好的一个）

        Args:
            message_id: 来自 chat() 返回值的消息 id。
            rating_type: 评分类型，"thumbs"、"stars" 或 "pairwise"。
            score: 数值评分（thumbs 使用 >=0.5 为赞，stars 使用 1-5 分）。
            comment: 可选的文字评价。
            preferred_index: 配对比较时，偏好的回答索引。

        Returns:
            反馈记录的字典格式，如果 RLHF 未启用则返回 None。
        """
        if not self.feedback_collector:
            return None  # RLHF 未启用

        # 根据评分类型构造 Rating 对象
        if rating_type == "thumbs":
            rating = Rating.thumbs_up(comment) if score and score >= 0.5 else Rating.thumbs_down(comment)
        elif rating_type == "stars":
            rating = Rating.stars(score or 3, comment)
        elif rating_type == "pairwise":
            rating = Rating.pairwise(preferred_index=preferred_index or 0, comment=comment)
        else:
            rating = Rating.thumbs_up(comment)  # 未知类型默认为点赞

        feedback = await self.feedback_collector.rate(message_id, rating)
        if feedback:
            return feedback.to_dict()  # 序列化为字典返回
        return None

    def get_rlhf_stats(self) -> dict[str, Any] | None:
        """获取 RLHF 反馈统计信息。

        Returns:
            反馈统计数据字典，包含总评分次数、平均分数等。RLHF 未启用时返回 None。
        """
        if not self.feedback_collector:
            return None
        import asyncio
        return asyncio.run(self.feedback_collector.get_stats())  # 同步包装异步方法

    # ═══════════════════════════════════════════════════════════════
    # 多模态（Multimodal）相关方法
    # ═══════════════════════════════════════════════════════════════

    async def chat_multimodal(
        self,
        text: str = "",
        images: list[str] | None = None,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        """处理带图片的多模态消息。

        支持文本+图片的组合输入。图片可以是 HTTP(S) URL 或本地文件路径。
        如果没有提供图片，则回退到纯文本的 chat() 方法。

        Args:
            text: 文本输入内容。
            images: 图片 URL 或本地路径列表。
            session_id: 可选的会话 id。

        Returns:
            与 chat() 相同格式的结果字典。
        """
        from src.multimodal.content_builder import build_chat_messages

        if not images:
            # 无图片时回退到纯文本聊天模式
            return await self.chat(text, session_id)

        session = await self.session_store.aget_or_create(session_id)
        provider = self.settings.llm_provider  # 获取 LLM 提供者类型（不同提供者图片处理方式不同）

        # 构建包含图片的多模态消息格式
        messages = build_chat_messages(
            user_message=text,
            images=images,
            provider=provider,
        )

        # 将会话历史消息合并到当前消息列表中
        full_messages = []
        for msg in session.messages:
            full_messages.append({"role": msg.role, "content": msg.content})
        full_messages.extend(messages)

        # 执行 ReAct 循环（注意：当前仍使用纯文本 run 方法，多模态消息构建在上层处理）
        result = await self.react_loop.run(text, session)

        await self.session_store.asave(session)
        result["session_id"] = session.session_id
        return result

    async def shutdown(self) -> None:
        """优雅关闭 Agent 运行时，释放所有外部资源。

        清理顺序：
        1. 断开 MCP RAG 客户端连接（终止子进程）
        2. 关闭数据库连接池
        """
        if self._mcp_client and self._mcp_client.is_connected:
            try:
                await self._mcp_client.disconnect()
                logger.info("agent.mcp_rag_disconnected")
            except Exception as e:
                logger.warning("agent.mcp_rag_disconnect_error", error=str(e))

        if self._db_engine:
            try:
                await self._db_engine.disconnect()
                logger.info("agent.database_disconnected")
            except Exception as e:
                logger.warning("agent.database_disconnect_error", error=str(e))

        logger.info("agent.runtime_shutdown")


# ========== 全局运行时单例 ==========
_runtime: AgentRuntime | None = None  # 全局 Agent 运行时实例，延迟初始化


async def get_runtime() -> AgentRuntime:
    """获取或创建全局 Agent 运行时单例。

    首次调用时创建实例，后续调用返回同一个实例。
    使用单例模式避免重复初始化基础设施（LLM 连接、会话存储等）。

    Returns:
        全局唯一的 AgentRuntime 实例。
    """
    global _runtime
    if _runtime is None:
        _runtime = AgentRuntime()  # 首次调用时创建实例
    return _runtime
