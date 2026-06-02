"""MCP Server 启动器 — 将 Agent 的工具通过 MCP 协议对外暴露。

本文件提供了将 Agent 工具通过 MCP 协议暴露给外部的启动器。
使得 Agent 的工具可以被任何 MCP 兼容的客户端（Claude Desktop、其他 AI Agent 等）发现和调用。

启动方式：
  python -m src.mcp.integration.server_launcher --transport stdio
  python -m src.mcp.integration.server_launcher --transport http --port 9000
  python -m src.mcp.integration.server_launcher --transport ws --port 9001

演示场景：**Customer Support Intelligence（客户支持智能）**
  一个提供 CRM 类工具的 MCP 服务器，包含以下工具：
  - lookup_customer: 通过 ID 或 email 查找客户详情
  - lookup_order: 通过订单 ID 查找订单详情
  - lookup_product: 通过 SKU 查找产品目录信息
  - sentiment_analyze: 分析客户消息的情感倾向
  - knowledge_search: 搜索支持知识库

设计意图：
  此启动器的主要目的是演示 MCP 协议的能力——
  展示如何将一个包含多个工具的服务注册为 MCP 服务器，
  使得任何 MCP 客户端都可以发现和调用这些工具。

数据均为模拟数据（hardcoded），用于演示目的，
生产环境应替换为真实的数据库或 API 调用。
"""

from __future__ import annotations

import argparse
import asyncio
from typing import Any

import structlog

from src.mcp.server.server import MCPServer
from src.mcp.types import MCPTool

logger = structlog.get_logger(__name__)


def build_demo_scenario_server() -> MCPServer:
    """构建一个设计良好的演示场景 MCP 服务器。

    Scenario: **Customer Support Intelligence（客户支持智能）**
    提供类 CRM 工具，供客户支持 Agent 使用：
    - lookup_customer: 通过客户 ID 或 email 查找客户详情
    - lookup_order: 通过订单 ID 查找订单详情
    - lookup_product: 通过 SKU 查找产品目录信息
    - sentiment_analyze: 分析客户消息的情感倾向
    - knowledge_search: 搜索支持知识库

    Returns:
        配置好所有演示工具的 MCPServer 实例
    """
    server = MCPServer(
        name="customer-support-intelligence",
        version="1.0.0",
        instructions="CRM and support tools for AI-powered customer service.",
    )

    # ── 模拟数据 ──
    # 以下数据为演示用途的硬编码数据

    # 客户数据库（模拟）
    _customers = {
        "C001": {"name": "Acme Corp", "email": "contact@acme.com", "tier": "enterprise", "since": "2023-01-15"},
        "C002": {"name": "Beta LLC", "email": "hello@beta.io", "tier": "pro", "since": "2024-03-01"},
        "C003": {"name": "Gamma Inc", "email": "team@gamma.dev", "tier": "starter", "since": "2025-06-10"},
    }
    _customers_by_email = {v["email"]: v for v in _customers.values()}  # email 索引映射

    # 订单数据库（模拟）
    _orders = {
        "ORD-1001": {"customer_id": "C001", "product_sku": "SKU-A100", "quantity": 10, "status": "shipped", "total": 4999.00},
        "ORD-1002": {"customer_id": "C001", "product_sku": "SKU-B200", "quantity": 2, "status": "pending", "total": 199.98},
        "ORD-1003": {"customer_id": "C002", "product_sku": "SKU-C300", "quantity": 1, "status": "delivered", "total": 89.99},
    }

    # 产品目录（模拟）
    _products = {
        "SKU-A100": {"name": "Enterprise Analytics Suite", "category": "Software", "price": 499.90},
        "SKU-B200": {"name": "Data Connector Pro", "category": "Integration", "price": 99.99},
        "SKU-C300": {"name": "Report Builder Basic", "category": "Reporting", "price": 89.99},
    }

    # 知识库文章（模拟）
    _kb_articles = [
        {"id": "KB001", "title": "How to reset your API key", "tags": ["api", "security", "setup"]},
        {"id": "KB002", "title": "Troubleshooting connection timeouts", "tags": ["network", "debugging"]},
        {"id": "KB003", "title": "Understanding rate limits", "tags": ["api", "limits", "billing"]},
        {"id": "KB004", "title": "Data export best practices", "tags": ["data", "export", "reporting"]},
    ]

    # ── 注册工具 ──

    # 1. lookup_customer — 客户查询工具
    def lookup_customer(customer_id: str = "", email: str = "") -> dict[str, Any]:
        """根据客户 ID 或 email 查找客户详情。

        支持两种查询方式：
        - 按 customer_id（如 "C001"）精确匹配
        - 按 email 精确匹配

        两种方式都提供时，customer_id 优先。
        """
        if customer_id and customer_id in _customers:  # 按 ID 查找
            return {"found": True, "customer": _customers[customer_id]}
        if email and email in _customers_by_email:  # 按 email 查找
            return {"found": True, "customer": _customers_by_email[email]}
        return {"found": False, "message": f"No customer found for id={customer_id} email={email}"}

    server.register_tool(
        name="lookup_customer",
        description="Look up a customer by ID (e.g. C001) or email address.",
        handler=lookup_customer,
        input_schema={
            "type": "object",
            "properties": {
                "customer_id": {"type": "string", "description": "Customer ID like C001, C002, etc."},
                "email": {"type": "string", "description": "Customer email address"},
            },
        },
    )

    # 2. lookup_order — 订单查询工具（带关联数据增强）
    def lookup_order(order_id: str) -> dict[str, Any]:
        """查找订单并附带客户和产品详情。

        除了返回订单本身的信息外，还自动关联查询：
        - 客户名称（通过 orders 中的 customer_id）
        - 产品名称和类别（通过 orders 中的 product_sku）
        """
        order = _orders.get(order_id)
        if not order:  # 订单不存在
            return {"found": False, "message": f"Order {order_id} not found"}

        # 关联查询客户和产品信息
        customer = _customers.get(order["customer_id"], {})
        product = _products.get(order["product_sku"], {})
        return {
            "found": True,
            "order": order,
            "customer_name": customer.get("name", "Unknown"),
            "product_name": product.get("name", "Unknown"),
            "product_category": product.get("category", "Unknown"),
        }

    server.register_tool(
        name="lookup_order",
        description="Look up an order by ID (e.g. ORD-1001). Returns enriched order with customer and product details.",
        handler=lookup_order,
        input_schema={
            "type": "object",
            "properties": {
                "order_id": {"type": "string", "description": "Order ID like ORD-1001"},
            },
            "required": ["order_id"],  # order_id 为必填参数
        },
    )

    # 3. lookup_product — 产品查询工具
    def lookup_product(sku: str) -> dict[str, Any]:
        """按 SKU 查找产品信息。

        返回产品的名称、类别和价格。
        """
        product = _products.get(sku)
        if not product:  # 产品不存在
            return {"found": False, "message": f"Product {sku} not found"}
        return {"found": True, "product": product}

    server.register_tool(
        name="lookup_product",
        description="Look up a product by SKU (e.g. SKU-A100). Returns product name, category, and price.",
        handler=lookup_product,
        input_schema={
            "type": "object",
            "properties": {
                "sku": {"type": "string", "description": "Product SKU like SKU-A100"},
            },
            "required": ["sku"],
        },
    )

    # 4. sentiment_analyze — 情感分析工具（基于关键词的简单实现）
    def sentiment_analyze(text: str) -> dict[str, Any]:
        """基于关键词的简单情感分析。

        通过统计文本中正向/负向/紧急关键词的数量来判断情感倾向。
        这是演示用途的简单实现，生产环境应使用 NLP 模型。

        判断逻辑：
          - 正向关键词数 > 负向关键词数 → positive
          - 负向关键词数 > 正向关键词数 → negative
          - 相等 → neutral
        """
        # 关键词列表
        positive = ["thank", "great", "excellent", "happy", "love", "helpful", "amazing", "perfect"]
        negative = ["angry", "frustrated", "broken", "terrible", "bad", "hate", "useless", "slow", "bug"]
        urgent = ["urgent", "asap", "immediately", "down", "critical", "emergency"]

        text_lower = text.lower()  # 统一转小写进行匹配
        pos_count = sum(1 for w in positive if w in text_lower)  # 统计正向词
        neg_count = sum(1 for w in negative if w in text_lower)  # 统计负向词
        urg_count = sum(1 for w in urgent if w in text_lower)  # 统计紧急词

        # 根据关键词数量比较判断情感
        if pos_count > neg_count:
            sentiment = "positive"
        elif neg_count > pos_count:
            sentiment = "negative"
        else:
            sentiment = "neutral"

        return {
            "sentiment": sentiment,
            "positive_keywords": pos_count,
            "negative_keywords": neg_count,
            "urgent": urg_count > 0,  # 是否包含紧急关键词
            "confidence": round(abs(pos_count - neg_count) / max(pos_count + neg_count, 1), 2),  # 置信度
        }

    server.register_tool(
        name="sentiment_analyze",
        description="Analyze the sentiment of a customer message. Returns sentiment (positive/negative/neutral) and urgency flag.",
        handler=sentiment_analyze,
        input_schema={
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "The customer message text to analyze"},
            },
            "required": ["text"],
        },
    )

    # 5. knowledge_search — 知识库搜索工具
    def knowledge_search(query: str, tag: str = "") -> dict[str, Any]:
        """搜索支持知识库。

        支持按查询关键词和可选的标签过滤进行搜索。
        搜索范围：文章标题 + 标签。

        匹配逻辑：
          - 如果指定了 tag，只搜索包含该标签的文章
          - query 关键词在标题或标签中进行文本匹配
        """
        query_lower = query.lower()
        results = []
        for article in _kb_articles:
            title_lower = article["title"].lower()
            # 标签匹配：如果指定了 tag 且文章标签中不包含，则跳过
            tag_match = not tag or tag in article["tags"]
            # 文本匹配：query 出现在标题或标签中
            text_match = query_lower in title_lower or any(query_lower in t for t in article["tags"])
            if tag_match and text_match:  # 同时满足标签和文本条件
                results.append(article)

        return {"query": query, "results": results, "total": len(results)}

    server.register_tool(
        name="knowledge_search",
        description="Search the support knowledge base for articles matching a query and optional tag filter.",
        handler=knowledge_search,
        input_schema={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query for knowledge base articles"},
                "tag": {"type": "string", "description": "Optional tag filter (e.g. 'api', 'security', 'network')"},
            },
            "required": ["query"],
        },
    )

    logger.info("mcp.demo_server_built", tools=len(server.registry.list_tools()))
    return server


async def run_server(transport: str = "stdio", host: str = "0.0.0.0", port: int = 9000) -> None:
    """构建并启动 MCP 服务器。

    目前仅支持 stdio 传输方式，HTTP 和 WebSocket 支持待完善。

    Args:
        transport: 传输方式（"stdio" / "http" / "ws"）
        host: HTTP/WS 监听地址
        port: HTTP/WS 监听端口
    """
    server = build_demo_scenario_server()

    if transport == "stdio":  # 本地子进程模式（Claude Desktop 风格）
        logger.info("mcp.launcher.starting_stdio")
        await server.serve_stdio()
    else:  # HTTP 和 WebSocket 模式当前尚未完整实现
        logger.error("mcp.launcher.unsupported_transport", transport=transport)


def main() -> None:
    """CLI 入口点。

    解析命令行参数并启动 MCP 服务器。
    支持的参数：
      --transport: 传输协议（stdio/http/ws），默认 stdio
      --host: HTTP/WS 绑定地址，默认 0.0.0.0
      --port: HTTP/WS 绑定端口，默认 9000
    """
    parser = argparse.ArgumentParser(description="MCP Server Launcher")
    parser.add_argument(
        "--transport",
        choices=["stdio", "http", "ws"],
        default="stdio",
        help="Transport protocol (default: stdio)",
    )
    parser.add_argument("--host", default="0.0.0.0", help="Bind host for HTTP/WS transports")
    parser.add_argument("--port", type=int, default=9000, help="Bind port for HTTP/WS transports")

    args = parser.parse_args()
    # 使用 asyncio.run 启动异步服务器
    asyncio.run(run_server(transport=args.transport, host=args.host, port=args.port))


if __name__ == "__main__":
    main()