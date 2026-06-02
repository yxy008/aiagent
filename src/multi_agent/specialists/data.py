"""DataAgent —— 拥有计算器、天气和股票工具的数据分析专家。
该文件在多智能体架构中的角色：
  DataAgent 是 SpecialistAgent 的子类，专门负责精确计算、数据格式化和
  金融分析。拥有 calculator、weather、stocks 三个工具，适合数值推理、
  财务指标计算和天气数据分析等任务。

角色定位：精确计算、数据格式化、金融分析
最佳场景：算术计算、股票数据查询、天气分析、数值推理
"""

from src.multi_agent.specialist import SpecialistAgent
from src.tools.registry import ToolRegistry
from src.tools.calculator.calculator import calculator_tool
from src.tools.weather.weather import weather_tool
from src.tools.stocks.stocks import stocks_tool


class DataAgent(SpecialistAgent):
    """数据分析与计算专家 Agent。

    继承自 SpecialistAgent，重写了 _get_system_prompt() 方法，
    添加了数据分析领域特有的行为指导规则。

    属性：
        max_iterations: ReAct 循环最大迭代次数（默认 5 次）
    """

    def __init__(self, llm_provider, max_iterations: int = 5):
        # 创建工具注册表，注册计算、天气、股票三个工具
        tool_registry = ToolRegistry()
        tool_registry.register(calculator_tool)  # 数学计算器
        tool_registry.register(weather_tool)     # 天气数据查询
        tool_registry.register(stocks_tool)      # 股票行情查询

        super().__init__(
            name="DataAgent",
            role_description=(
                "You are a data analysis specialist with access to a calculator, "
                "weather data, and stock market data. "
                "Your job is to perform precise calculations, fetch financial data, "
                "analyze numerical information, and format results clearly. "
                "Be precise with numbers and always show your work."
            ),
            tool_registry=tool_registry,
            llm_provider=llm_provider,
            max_iterations=max_iterations,
        )

    def _get_system_prompt(self, task):
        """构建 DataAgent 专用的系统提示词。

        在基类系统提示词的基础上，追加数据分析领域特有的行为规范：
        逐步展示计算过程、格式化数字、注明假设条件等。

        参数：
            task: 当前任务节点

        返回：
            完整的系统提示词字符串
        """
        # 首先获取基类的通用系统提示词
        prompt = super()._get_system_prompt(task)
        # 追加数据分析专家的特定行为指导
        prompt += (
            "\n\nWhen analyzing data:\n"
            "1. Use the calculator for any computations\n"
            "2. Fetch stock data when financial metrics are needed\n"
            "3. Show your calculations step by step\n"
            "4. Format numbers clearly (e.g., $1,234,567 or 12.5%)\n"
            "5. Note any assumptions made in your calculations"
        )
        return prompt