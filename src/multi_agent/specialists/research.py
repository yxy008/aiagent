"""ResearchAgent —— 仅可访问 web_search 工具的研究专家。
该文件在多智能体架构中的角色：
  ResearchAgent 是 SpecialistAgent 的子类，专门负责信息搜集、事实核查
  和来源引用。只能使用 web_search 工具进行网络搜索，适合查找市场数据、
  竞争情报、法规要求等需要网络信息支撑的任务。

角色定位：信息收集、事实核查、来源引用
最佳场景：网络搜索、查找数据、收集市场情报
"""

from src.multi_agent.specialist import SpecialistAgent
from src.tools.registry import ToolRegistry
from src.tools.search.web_search import web_search_tool


class ResearchAgent(SpecialistAgent):
    """网络搜索与信息收集专家 Agent。

    继承自 SpecialistAgent，重写了 _get_system_prompt() 方法，
    添加了搜索研究领域特有的行为指导规则。

    属性：
        max_iterations: ReAct 循环最大迭代次数（默认 5 次）
    """

    def __init__(self, llm_provider, max_iterations: int = 5):
        # 创建只包含 web_search 工具的工具注册表
        tool_registry = ToolRegistry()
        tool_registry.register(web_search_tool)  # 仅注册网络搜索工具

        super().__init__(
            name="ResearchAgent",
            role_description=(
                "You are a research specialist with access to web search. "
                "Your job is to gather information from the web, verify facts, "
                "and cite sources. Search for specific data points, market trends, "
                "competitor information, regulatory requirements, and any factual "
                "information needed for analysis. Always be specific and cite what you find."
            ),
            tool_registry=tool_registry,
            llm_provider=llm_provider,
            max_iterations=max_iterations,
        )

    def _get_system_prompt(self, task):
        """构建 ResearchAgent 专用的系统提示词。

        在基类系统提示词的基础上，追加研究领域特有的行为规范：
        使用 web_search、引用来源、区分事实与观点等。

        参数：
            task: 当前任务节点

        返回：
            完整的系统提示词字符串
        """
        # 首先获取基类的通用系统提示词
        prompt = super()._get_system_prompt(task)
        # 追加研究专家的特定行为指导
        prompt += (
            "\n\nWhen researching:\n"
            "1. Use web_search to find relevant, up-to-date information\n"
            "2. Cite specific data points, numbers, and sources\n"
            "3. Distinguish between facts, estimates, and opinions\n"
            "4. If you cannot find specific data, state what you searched for and why it wasn't found\n"
            "5. Format your response with clear sections and bullet points"
        )
        return prompt