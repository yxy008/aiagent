"""股票查询工具模块 - 封装 Alpha Vantage API 提供金融市场数据。

本模块通过 Alpha Vantage API 获取股票和金融市场数据。

数据来源：
    API 提供商：Alpha Vantage（https://www.alphavantage.co/）
    认证方式：   通过环境变量 ALPHA_VANTAGE_API_KEY 提供 API 密钥
    免费额度：   每分钟 5 次调用，每天 500 次调用

支持的功能：
    - GLOBAL_QUOTE：        实时全球报价（当前价格、涨跌幅、成交量等）
    - OVERVIEW：            公司概览（名称、行业、市值、PE 比率等）
    - TIME_SERIES_DAILY：   日线历史数据（最近 7 天）
    - TIME_SERIES_INTRADAY：盘中分时数据（1/5/15/30/60 分钟间隔）

API 端点：
    https://www.alphavantage.co/query

支持的股票代码格式：
    - 美股：AAPL、TSLA、MSFT 等
    - 港股：0700.HK（腾讯）、9988.HK（阿里巴巴）等
    - A股：600000.SHG（浦发银行）、000002.SHZ 等
"""

import os  # 用于读取环境变量中的 API 密钥
from typing import Any

import httpx  # HTTP 客户端库，用于异步 API 调用

from src.tools.base import ToolDefinition  # 工具定义基类


async def get_stock(symbol: str, function: str = "GLOBAL_QUOTE", interval: str = "5min") -> dict[str, Any]:
    """获取股票市场数据。

    Alpha Vantage API 根据 function 参数返回不同类型的数据。
    所有数据通过 GET 请求获取，参数通过查询字符串传递。

    参数：
        symbol:   股票代码（例如 "AAPL"、"SONY"、"TSLA"、"0700.HK"）
        function: 数据类型，可选值：
                  - "GLOBAL_QUOTE"（默认）：当前实时报价
                  - "OVERVIEW"：公司基本面概览
                  - "TIME_SERIES_DAILY"：日线历史数据
                  - "TIME_SERIES_INTRADAY"：盘中分时数据
        interval: 分时数据的时间间隔（仅在 function="TIME_SERIES_INTRADAY" 时使用）
                  可选值："1min"、"5min"（默认）、"15min"、"30min"、"60min"

    返回：
        根据 function 参数返回不同结构的数据字典，详见 _normalize_stock_data() 函数。
        失败时返回 {"error": "错误信息"}
    """
    # 从环境变量读取 API 密钥
    api_key = os.getenv("ALPHA_VANTAGE_API_KEY", "")
    if not api_key:
        # API 密钥未配置：返回友好错误信息
        return {"error": "ALPHA_VANTAGE_API_KEY not configured. Set it in .env or environment."}

    # ---- 构建 API 请求参数 ----
    params: dict[str, Any] = {
        "function": function,       # 数据类型：GLOBAL_QUOTE/OVERVIEW/TIME_SERIES_DAILY/TIME_SERIES_INTRADAY
        "symbol": symbol.upper(),   # 股票代码转大写（Alpha Vantage 要求大写）
        "apikey": api_key,          # API 认证密钥
    }

    # 分时数据需要额外的 interval 和 outputsize 参数
    if function == "TIME_SERIES_INTRADAY":
        params["interval"] = interval                    # 数据间隔（1min/5min/15min/30min/60min）
        params["outputsize"] = "compact"                 # compact 返回最近 100 条数据（full 返回完整历史）

    async with httpx.AsyncClient() as client:  # 创建异步 HTTP 客户端
        response = await client.get(
            "https://www.alphavantage.co/query",  # Alpha Vantage 统一查询端点
            params=params,                         # 所有参数通过查询字符串传递
            timeout=15.0,                          # HTTP 超时 15 秒
        )
        response.raise_for_status()  # 非 200 状态码抛出异常
        data = response.json()       # 解析 JSON 响应

        # ---- 检查 API 层面的错误 ----
        # Alpha Vantage 在 HTTP 200 响应体中也可能返回错误
        if "Error Message" in data:
            # API 返回错误信息（如无效的股票代码、不支持的参数）
            return {"error": data["Error Message"]}
        if "Note" in data:
            # API 调用频率限制已达上限（免费版每分钟 5 次/每天 500 次）
            return {"error": "API rate limit reached. Please try again later."}

        # 调用归一化函数，将 Alpha Vantage 的冗长响应格式转化为简洁的结构化数据
        return _normalize_stock_data(data, function, symbol.upper())


def _normalize_stock_data(raw: dict[str, Any], function: str, symbol: str) -> dict[str, Any]:
    """将 Alpha Vantage 冗长的原始响应格式化为更简洁的结构。

    Alpha Vantage 的 API 响应格式比较冗长（字段名如 "01. symbol"、"05. price" 等），
    该函数将各种 function 类型的响应提炼为更易读的格式。

    参数：
        raw:      Alpha Vantage API 的原始 JSON 响应
        function: 请求的数据类型（决定如何解析）
        symbol:   大写的股票代码

    返回：
        根据 function 格式化后的结构化数据字典
    """
    if function == "GLOBAL_QUOTE":
        # 全球报价：当前股票的实时价格和行情数据
        # API 响应格式：{"Global Quote": {"01. symbol": ...}}
        quote = raw.get("Global Quote", {})
        return {
            "symbol": quote.get("01. symbol", symbol),     # 股票代码
            "price": float(quote.get("05. price", 0)),     # 当前价格
            "change": float(quote.get("09. change", 0)),   # 涨跌金额
            "change_percent": quote.get("10. change percent", "0%"),  # 涨跌百分比
            "volume": int(quote.get("06. volume", 0)),     # 成交量
            "previous_close": float(quote.get("08. previous close", 0)),  # 前收盘价
            "open": float(quote.get("02. open", 0)),       # 今日开盘价
            "high": float(quote.get("03. high", 0)),       # 今日最高价
            "low": float(quote.get("04. low", 0)),         # 今日最低价
            "latest_trading_day": quote.get("07. latest trading day", ""),  # 最新交易日
        }

    if function == "OVERVIEW":
        # 公司概览：基本面信息，包括公司介绍、财务指标等
        return {
            "symbol": raw.get("Symbol", symbol),       # 股票代码
            "name": raw.get("Name", ""),               # 公司全名
            "description": raw.get("Description", ""), # 公司业务描述
            "sector": raw.get("Sector", ""),           # 所属行业板块
            "industry": raw.get("Industry", ""),       # 所属细分行业
            "market_cap": raw.get("MarketCapitalization", ""),  # 总市值
            "pe_ratio": raw.get("PERatio", ""),        # 市盈率（PE Ratio）
            "eps": raw.get("EPS", ""),                 # 每股收益（EPS）
            "dividend_yield": raw.get("DividendYield", ""),     # 股息率
            "52_week_high": raw.get("52WeekHigh", ""),          # 52 周最高价
            "52_week_low": raw.get("52WeekLow", ""),            # 52 周最低价
            "country": raw.get("Country", ""),         # 公司所在国家
            "currency": raw.get("Currency", ""),       # 交易货币
        }

    if function == "TIME_SERIES_DAILY":
        # 日线数据：每天的开盘价、最高价、最低价、收盘价和成交量
        # API 响应格式：{"Time Series (Daily)": {"2024-01-15": {"1. open": ...}}}
        series = raw.get("Time Series (Daily)", {})
        recent = {}
        # 按日期降序排序，取最近 7 天的数据
        for date, values in sorted(series.items(), reverse=True)[:7]:
            recent[date] = {
                "open": float(values["1. open"]),     # 当日开盘价
                "high": float(values["2. high"]),     # 当日最高价
                "low": float(values["3. low"]),       # 当日最低价
                "close": float(values["4. close"]),   # 当日收盘价
                "volume": int(values["5. volume"]),   # 当日成交量
            }
        return {"symbol": symbol, "daily": recent}

    if function == "TIME_SERIES_INTRADAY":
        # 分时数据：盘中每 N 分钟的数据点
        # 键名根据间隔而异，如 "Time Series (5min)"，需要通过查找获取
        series_key = [k for k in raw if "Time Series" in k]  # 动态找到时间序列键名
        if series_key:
            series = raw.get(series_key[0], {})
            recent = {}
            # 按时间降序排序，取最近 10 个数据点
            for time, values in sorted(series.items(), reverse=True)[:10]:
                recent[time] = {
                    "open": float(values["1. open"]),     # 该时间段开盘价
                    "high": float(values["2. high"]),     # 该时间段最高价
                    "low": float(values["3. low"]),       # 该时间段最低价
                    "close": float(values["4. close"]),   # 该时间段收盘价
                    "volume": int(values["5. volume"]),   # 该时间段成交量
                }
            return {"symbol": symbol, "intraday": recent}

    # 未知的数据类型：返回原始数据摘要
    return {"symbol": symbol, "raw_summary": "Data received but format unrecognized."}


# ============================================================================
# 工具定义实例 — 向 ToolRegistry 注册此工具的入口
# ============================================================================
stocks_tool = ToolDefinition(
    name="stocks",
    description="Get stock market data: current price, company overview, historical prices. Use for financial queries about public companies. Input the ticker symbol (e.g. AAPL).",
    parameters={
        "type": "object",
        "properties": {
            "symbol": {
                "type": "string",
                "description": "Stock ticker symbol (e.g. 'AAPL', 'TSLA', 'SONY', '0700.HK')",
            },
            "function": {
                "type": "string",
                # 限定可选的数据类型
                "enum": ["GLOBAL_QUOTE", "OVERVIEW", "TIME_SERIES_DAILY", "TIME_SERIES_INTRADAY"],
                "description": "Data type: GLOBAL_QUOTE (current price), OVERVIEW (company info), TIME_SERIES_DAILY (historical daily), TIME_SERIES_INTRADAY (intraday)",
                "default": "GLOBAL_QUOTE",  # 默认查询实时报价
            },
        },
        "required": ["symbol"],  # symbol 是必选参数
    },
    handler=get_stock,  # 绑定异步处理器函数
    metadata={
        "category": "data",            # 工具分类：数据类
        "display_name": "股票查询",
        "description_zh": "获取股票市场数据：当前价格、公司概览、历史价格。输入股票代码(如 AAPL)",
        "category_zh": "数据",
        "cost_estimate_usd": 0.0,      # 免费 API 额度
        "timeout_ms": 15000,           # 超时 15 秒：API 响应可能较慢
        "max_retries": 2,              # 最多重试 2 次
        "requires_auth": True,         # 需要 API 密钥认证
        "parallelizable": True,        # 可并行查询不同股票
        "sandbox_required": False,     # 无需沙箱
        "risk_level": "low",           # 低风险：只读操作
    },
)