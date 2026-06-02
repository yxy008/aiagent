"""网页搜索工具模块 - 封装 Tavily 或 Brave Search API 的网页搜索功能。

本模块提供统一的网页搜索入口。在启动时通过 init_search_provider() 初始化
搜索提供商（默认使用 Tavily），后续所有搜索请求都通过模块级的 _provider 处理。

支持的搜索引擎：
    - Tavily（默认）：AI 优化的搜索引擎，返回结构化结果
    - Brave Search：隐私友好的搜索引擎

工作流程：
    1. 启动时调用 init_search_provider() 选择并初始化搜索提供商
    2. 用户请求搜索时调用 search_web() 函数
    3. 函数内部通过已初始化的 _provider 执行实际搜索
    4. 返回统一格式的搜索结果字典
"""

from typing import Any

from src.tools.base import ToolDefinition  # 工具定义基类
from src.tools.search.providers import SearchProvider, create_search_provider  # 搜索提供商接口和工厂

# 模块级搜索提供商实例，在 init_search_provider() 中初始化
# 使用模块级变量避免每次搜索都重新创建提供商对象
_provider: SearchProvider | None = None


def init_search_provider(provider_name: str = "tavily") -> None:
    """在应用启动时初始化搜索提供商。

    该函数通常由应用入口点在启动流程中调用一次。
    初始化后，所有后续的搜索请求都通过已初始化的 _provider 处理。

    参数：
        provider_name: 提供商名称，可选 "tavily"（默认）或 "brave"
    """
    global _provider  # 声明使用模块级变量
    _provider = create_search_provider(provider_name)  # 工厂方法创建对应提供商


async def search_web(query: str, num_results: int = 5) -> dict[str, Any]:
    """搜索网页并返回结构化结果。

    如果搜索提供商尚未初始化（_provider 为 None），会自动调用
    init_search_provider() 使用默认的 Tavily 提供商进行初始化。

    参数：
        query:       搜索查询字符串，建议使用精确关键词以获得更好结果
        num_results: 返回结果数量，有效范围为 1-10，默认 5

    返回：
        {
            "query": str,         # 原始搜索查询
            "results": [          # 搜索结果列表
                {
                    "title": "结果标题",
                    "url": "结果URL",
                    "snippet": "内容摘要",
                    ...
                },
                ...
            ],
            "result_count": int,  # 实际返回的结果数量
        }
    """
    global _provider  # 声明使用模块级变量
    if _provider is None:
        # 懒初始化：如果提供商尚未初始化，使用默认的 Tavily
        init_search_provider()

    # 确保 num_results 在有效范围 [1, 10] 内
    # max(1, ...) 确保至少返回 1 条结果
    # min(..., 10) 确保不超过 10 条结果
    results = await _provider.search(query, max(1, min(num_results, 10)))
    return {
        "query": query,              # 回传原始查询
        "results": results,          # 解析后的结构化结果列表
        "result_count": len(results),  # 实际结果数（可能因限制而少于请求数）
    }


# ============================================================================
# 工具定义实例 — 向 ToolRegistry 注册此工具的入口
# ============================================================================
web_search_tool = ToolDefinition(
    name="web_search",
    description="Search the web for current information. Use this when you need facts, news, or information you don't have. Returns titles, URLs, and snippets.",
    parameters={
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": "The search query. Be specific and include keywords for better results.",
            },
            "num_results": {
                "type": "integer",
                "description": "Number of results to return (1-10, default 5).",
                "default": 5,       # 默认返回 5 条结果
            },
        },
        "required": ["query"],      # query 是必选参数
    },
    handler=search_web,  # 绑定异步处理器函数
    metadata={
        "category": "search",          # 工具分类：搜索类
        "display_name": "网络搜索",
        "description_zh": "搜索互联网获取最新信息，返回标题、链接和摘要",
        "category_zh": "搜索",
        "cost_estimate_usd": 0.001,    # 预估费用：每次搜索约 0.001 美元
        "timeout_ms": 15000,           # 超时 15 秒：API 调用可能较慢
        "max_retries": 2,              # 最多重试 2 次：网络波动时提高成功率
        "requires_auth": False,        # 默认使用免费额度，可选付费计划
        "parallelizable": True,        # 可并行搜索（不同查询相互独立）
        "sandbox_required": False,     # 无需沙箱
        "risk_level": "low",           # 低风险：只读操作
    },
)