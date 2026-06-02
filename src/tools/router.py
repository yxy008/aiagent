"""工具路由器模块 - 基于意图的工具选择，作为 LLM function-calling 的备用路由方案。

主要路由由 LLM 通过 function-calling 完成。本模块提供备用路由：
当 LLM 的响应格式异常或不包含正确的工具调用指令时，
通过匹配用户文本中的关键词模式来推断应该使用哪个工具。

路由策略：
    1. 优先使用 LLM function-calling 结果
    2. 如果 LLM 没有返回有效工具调用，调用 route_by_intent() 作为回退
    3. route_by_intent() 通过正则表达式匹配用户输入文本，推断意图
"""

import re  # 正则表达式，用于关键词模式匹配

import structlog  # 结构化日志库

from src.tools.registry import ToolRegistry  # 需要访问注册表确认工具是否存在

logger = structlog.get_logger(__name__)  # 创建模块级日志记录器

# 关键词到工具的映射表，用于基于意图的回退路由
# 每个工具对应一组正则表达式模式，匹配用户输入中的关键词
# 模式中的 \b 是单词边界，防止部分匹配（如 "search" 不会被 "research" 触发）
INTENT_PATTERNS: dict[str, list[str]] = {
    "web_search": [
        r"\bsearch\b",         # 搜索
        r"\bfind\b",           # 查找
        r"\blookup\b",         # 查询
        r"\bgoogle\b",         # Google
        r"\bwhat is\b",        # 什么是什么
        r"\bwho is\b",         # 谁是谁
        r"\bhow (to|do|does)\b",  # 如何/怎样
        r"\bnews\b",           # 新闻
        r"\binformation about\b",  # 关于...的信息
        r"\btell me about\b",  # 告诉我关于
        r"\bdefine\b",         # 定义
        r"\bmeaning of\b",     # ...的含义
    ],
    "calculator": [
        r"\bcalculate\b",      # 计算
        r"\bcompute\b",        # 运算
        r"\bmath\b",           # 数学
        r"\bevaluate\b",       # 求值
        r"\d+\s*[\+\-\*\/\^]\s*\d+",  # 包含运算符的数字表达式（如 2+3、10*5）
        r"\bsquare root\b",    # 平方根
        r"\bpercent\b",        # 百分比
        r"\bsum\b",            # 求和
        r"\baverage\b",        # 平均值
        r"\bconvert\b.*\b(?:to|into)\b",  # 单位转换
    ],
    "weather": [
        r"\bweather\b",        # 天气
        r"\btemperature\b",    # 温度
        r"\bforecast\b",       # 预报
        r"\bhow (hot|cold|warm)\b",  # 多热/多冷/多暖和
        r"\bhumidity\b",       # 湿度
        r"\brain\b",           # 下雨
        r"\bsunny\b",          # 晴天
        r"\bcloudy\b",         # 多云
        r"\bclimate\b",        # 气候
    ],
    "stocks": [
        r"\bstock\b",          # 股票
        r"\bshare\b",          # 股份
        r"\bprice of\b",       # ...的价格
        r"\bticker\b",         # 股票代码
        r"\bNASDAQ\b",         # 纳斯达克
        r"\bNYSE\b",           # 纽约证券交易所
        r"\btrading\b",        # 交易
        r"\bmarket cap\b",     # 市值
        r"\bdividend\b",       # 股息
        r"\bEPS\b",            # 每股收益
        r"\bP/E\b",            # 市盈率
        r"\$\w+",              # 美元符号开头的词（如 $AAPL）
        r"\b[A-Z]{1,5}\b.*\b(?:stock|price)\b",  # 大写字母后面跟着 stock/price
    ],
    "browser": [
        r"\bopen\b.*\b(?:website|page|url|browser)\b",  # 打开网站/页面/URL/浏览器
        r"\bnavigate\b",      # 导航
        r"\bgo to\b.*\b(?:site|page|web)\b",  # 前往站点/页面
        r"\bfill\b.*\bform\b",  # 填写表单
        r"\bclick\b.*\b(?:button|link)\b",  # 点击按钮/链接
        r"\bscreenshot\b",    # 截图
        r"\bbrowse\b",        # 浏览
    ],
}


class ToolRouter:
    """基于意图的工具路由备用方案。

    当 LLM 未能生成正确的 function/tool-call 时使用。
    通过将用户文本与关键词模式匹配来推荐合适的工具。

    使用方式：
        router = ToolRouter(registry)
        tool_name = router.route_by_intent("今天天气怎么样？")  # 返回 "weather"
        hint = router.get_tool_hint("计算 3+5 的结果")       # 返回推荐工具提示
    """

    def __init__(self, registry: ToolRegistry):
        """初始化工具路由器。

        参数：
            registry: ToolRegistry 实例，用于验证匹配到的工具是否确实存在
        """
        self.registry = registry

    def route_by_intent(self, text: str) -> str | None:
        """根据用户输入文本推断最可能需要的工具。

        对每个已注册工具，检查用户文本是否匹配其关键词模式。
        匹配得分最高（关键词命中数最多）的工具被视为最可能的选择。

        参数：
            text: 用户输入的文本（完整消息或摘要）

        返回：
            工具名称字符串（如 "weather"），如果没有足够强的匹配则返回 None
        """
        text_lower = text.lower()  # 统一转为小写，实现大小写不敏感匹配
        scores: dict[str, int] = {}  # 工具名 -> 匹配得分 的映射

        # 遍历所有意图模式，计算每个工具的匹配得分
        for tool_name, patterns in INTENT_PATTERNS.items():
            # 只有当该工具确实已在注册表中时才考虑（避免推荐不存在的工具）
            if tool_name not in self.registry._tools:
                continue
            score = 0  # 当前工具的关键词命中计数
            for pattern in patterns:
                if re.search(pattern, text_lower):  # 正则匹配用户文本
                    score += 1  # 每命中一个关键词，得分 +1
            if score > 0:
                scores[tool_name] = score  # 记录有匹配的工具

        if not scores:
            # 没有任何工具匹配关键词时，检查是否为一般性信息查询
            # 如果用户文本包含常见的疑问词，默认回退到 web_search
            if re.search(r"\b(what|who|when|where|why|how|tell|find|search)\b", text_lower):
                # 确认 web_search 工具确实已注册后返回
                return "web_search" if "web_search" in self.registry._tools else None
            return None  # 完全无法推断意图

        # 返回得分最高的工具名称
        return max(scores, key=scores.get)

    def get_tool_hint(self, text: str) -> str:
        """返回一条关于推荐工具的提示字符串，用于错误恢复提示。

        当 LLM 没有正确调用工具时，可以将此提示追加到对话中，
        引导 LLM 在下一轮尝试正确的工具调用。

        参数：
            text: 用户输入的文本

        返回：
            提示字符串，如 "Consider using the 'weather' tool: ..."，
            如果无法推荐则返回空字符串
        """
        tool_name = self.route_by_intent(text)  # 先推断工具
        if tool_name:
            tool = self.registry.get(tool_name)  # 获取工具的完整定义
            if tool:
                # 构造包含工具名称和描述的提示信息
                return f"Consider using the '{tool_name}' tool: {tool.description}"
        return ""  # 无法推荐时返回空字符串