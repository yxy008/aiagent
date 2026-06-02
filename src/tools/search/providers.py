"""搜索 API 提供商封装模块 - Tavily 和 Brave Search 的具体实现。

本模块定义了搜索提供商的统一接口（SearchProvider 基类）和两个具体实现：
    - TavilyProvider: 调用 Tavily Search API（AI 优化的搜索引擎）
    - BraveProvider:   调用 Brave Search API（隐私友好的搜索引擎）

工厂函数 create_search_provider() 根据名称创建对应提供商实例。

API 认证密钥通过以下方式获取（优先级从高到低）：
    1. 构造函数传入的 api_key 参数
    2. 环境变量 TAVILY_API_KEY（Tavily）或 BRAVE_API_KEY（Brave）
"""

import os  # 用于读取环境变量中的 API 密钥
from typing import Any

import httpx  # HTTP 客户端库，用于异步 API 调用


class SearchProvider:
    """搜索 API 提供商的基类接口。

    所有搜索提供商必须实现 search() 方法，该方法接受查询字符串和
    结果数量参数，返回统一格式的搜索结果列表。

    子类需要实现：
        async def search(self, query: str, num_results: int = 5) -> list[dict[str, Any]]
    """

    async def search(self, query: str, num_results: int = 5) -> list[dict[str, Any]]:
        """执行网页搜索（抽象方法，子类必须覆写）。

        参数：
            query: 搜索查询字符串
            num_results: 期望返回的结果数量

        返回：
            搜索结果字典列表，每个结果包含 title、url、snippet 等字段

        异常：
            NotImplementedError: 基类未实现，子类必须覆写
        """
        raise NotImplementedError


class TavilyProvider(SearchProvider):
    """Tavily Search API 提供商 — 专为 AI 优化设计的搜索引擎。

    Tavily 是面向 AI Agent 的搜索引擎，返回结构化的搜索结果，
    包含标题、URL、内容摘要和相关性评分。

    API 地址：https://api.tavily.com/search
    认证方式：API Key 通过请求体中的 api_key 字段传递
    """

    BASE_URL = "https://api.tavily.com/search"  # Tavily 搜索 API 端点

    def __init__(self, api_key: str | None = None):
        """初始化 Tavily 提供商。

        参数：
            api_key: API 密钥。如果为 None，则从环境变量 TAVILY_API_KEY 读取
        """
        self.api_key = api_key or os.getenv("TAVILY_API_KEY", "")  # 优先使用传入的密钥

    async def search(self, query: str, num_results: int = 5) -> list[dict[str, Any]]:
        """通过 Tavily API 执行网页搜索。

        HTTP 请求详情：
            方法：   POST
            端点：   https://api.tavily.com/search
            认证：   请求体中的 api_key 字段
            超时：   15 秒
            请求体参数：
                - api_key:       API 认证密钥（字符串）
                - query:         搜索查询（字符串）
                - max_results:   最大结果数（整数，1-10）
                - search_depth:  搜索深度，"basic" 或 "advanced"

        返回格式（统一为 SearchProvider 接口格式）：
            [
                {
                    "title":           "结果标题",
                    "url":             "结果 URL",
                    "snippet":         "内容摘要（来自 Tavily 的 content 字段）",
                    "relevance_score": 0.85  # Tavily 特有的相关性评分
                },
                ...
            ]

        异常：
            httpx.HTTPStatusError: API 返回非 2xx 状态码
            返回错误 dict:        API 密钥未配置时直接返回错误信息而非抛出异常
        """
        if not self.api_key:
            # API 密钥未配置：返回错误信息字典而非抛出异常，便于 LLM 理解错误原因
            return [{"error": "TAVILY_API_KEY not configured. Set it in .env or environment."}]

        async with httpx.AsyncClient() as client:  # 创建异步 HTTP 客户端
            # POST 请求：Tavily 将搜索参数放在 JSON 请求体中
            response = await client.post(
                self.BASE_URL,
                json={
                    "api_key": self.api_key,     # API 认证密钥
                    "query": query,              # 搜索查询
                    "max_results": num_results,  # 最大结果数
                    "search_depth": "basic",     # 搜索深度：basic 速度更快，advanced 更全面
                },
                timeout=15.0,  # HTTP 超时 15 秒
            )
            response.raise_for_status()  # 非 200 状态码抛出异常，由上层 ToolExecutor 处理
            data = response.json()  # 解析 JSON 响应

            # 将 Tavily 的 API 响应格式转换为统一的搜索结果格式
            return [
                {
                    "title": r.get("title", ""),              # 结果标题
                    "url": r.get("url", ""),                  # 结果 URL
                    "snippet": r.get("content", ""),          # Tavily 使用 content 字段作为摘要
                    "relevance_score": r.get("score", 0.0),   # Tavily 特有的相关性评分（0.0-1.0）
                }
                for r in data.get("results", [])  # 遍历 API 返回的 results 数组
            ]


class BraveProvider(SearchProvider):
    """Brave Search API 提供商 — 隐私友好的搜索引擎。

    Brave Search 是注重隐私保护的搜索引擎，不在请求中追踪用户。

    API 地址：https://api.search.brave.com/res/v1/web/search
    认证方式：通过 X-Subscription-Token HTTP 头传递 API 密钥
    """

    BASE_URL = "https://api.search.brave.com/res/v1/web/search"  # Brave 搜索 API 端点

    def __init__(self, api_key: str | None = None):
        """初始化 Brave 搜索提供商。

        参数：
            api_key: API 密钥。如果为 None，则从环境变量 BRAVE_API_KEY 读取
        """
        self.api_key = api_key or os.getenv("BRAVE_API_KEY", "")  # 优先使用传入的密钥

    async def search(self, query: str, num_results: int = 5) -> list[dict[str, Any]]:
        """通过 Brave Search API 执行网页搜索。

        HTTP 请求详情：
            方法：   GET
            端点：   https://api.search.brave.com/res/v1/web/search
            认证：   X-Subscription-Token HTTP 头
            超时：   15 秒
            查询参数：
                - q:     搜索查询（字符串）
                - count: 结果数量（整数）

        请求头：
            - Accept:             application/json（响应格式）
            - Accept-Encoding:    gzip（压缩传输）
            - X-Subscription-Token: API 密钥

        返回格式（统一为 SearchProvider 接口格式）：
            [
                {
                    "title":   "结果标题",
                    "url":     "结果 URL",
                    "snippet": "内容描述（来自 Brave 的 description 字段）"
                },
                ...
            ]

        注意：Brave Search 不提供 relevance_score，因此统一格式中无此字段。

        异常：
            httpx.HTTPStatusError: API 返回非 2xx 状态码
            返回错误 dict:        API 密钥未配置时直接返回错误信息
        """
        if not self.api_key:
            # API 密钥未配置：返回错误信息字典
            return [{"error": "BRAVE_API_KEY not configured. Set it in .env or environment."}]

        async with httpx.AsyncClient() as client:  # 创建异步 HTTP 客户端
            # GET 请求：Brave 将搜索参数放在查询字符串中（与 Tavily 的 POST 方式不同）
            response = await client.get(
                self.BASE_URL,
                params={"q": query, "count": num_results},  # 查询参数：q=搜索词, count=数量
                headers={
                    "Accept": "application/json",            # 要求 JSON 响应格式
                    "Accept-Encoding": "gzip",               # 启用 GZIP 压缩传输
                    "X-Subscription-Token": self.api_key,    # Brave 特有的认证头
                },
                timeout=15.0,  # HTTP 超时 15 秒
            )
            response.raise_for_status()  # 非 200 状态码抛出异常
            data = response.json()  # 解析 JSON 响应

            # 将 Brave 的 API 响应格式转换为统一的搜索结果格式
            # Brave 的结果在 data["web"]["results"] 中
            return [
                {
                    "title": r.get("title", ""),           # 结果标题
                    "url": r.get("url", ""),               # 结果 URL
                    "snippet": r.get("description", ""),   # Brave 使用 description 字段作为摘要
                }
                for r in data.get("web", {}).get("results", [])  # 嵌套获取 web.results
            ]


def create_search_provider(provider_name: str = "tavily") -> SearchProvider:
    """搜索提供商的工厂方法。

    根据提供商名称创建并返回对应的搜索提供商实例。
    默认使用 Tavily（AI 优化的搜索引擎）。

    参数：
        provider_name: 提供商名称："tavily"（默认）或 "brave"

    返回：
        对应类型的 SearchProvider 实例

    异常：
        无 — 未识别的名称会回退到默认的 TavilyProvider
    """
    if provider_name == "brave":
        return BraveProvider()  # 创建 Brave 搜索提供商
    # 默认和未知名称都回退到 Tavily
    return TavilyProvider()