"""BrowserAgent —— 仅可访问浏览器自动化工具。
该文件在多智能体架构中的角色：
  BrowserAgent 是 SpecialistAgent 的子类，专门负责网页交互、表单填写和
  动态内容提取。只拥有 browser 工具，适合需要直接访问特定网站、提取详细
  页面内容或与 Web 应用交互的任务。

角色定位：网页页面交互、表单填写、动态内容提取
最佳场景：导航到特定网站、提取详细信息、与 Web 表单交互、访问需要登录的内容
"""

from src.multi_agent.specialist import SpecialistAgent
from src.tools.registry import ToolRegistry
from src.tools.browser.browser_agent import browser_tool


class BrowserAgent(SpecialistAgent):
    """浏览器自动化专家 Agent。

    继承自 SpecialistAgent，重写了 _get_system_prompt() 方法，
    添加了浏览器交互领域特有的行为指导规则。

    相比 ResearchAgent，BrowserAgent 更适用于需要实际访问网页
    并与之交互的场景（如填写搜索表单、翻页、提取结构化内容）。

    属性：
        max_iterations: ReAct 循环最大迭代次数（默认 8 次，因浏览器操作较慢）
    """

    def __init__(self, llm_provider, max_iterations: int = 8):
        # 创建只包含 browser 工具的工具注册表
        tool_registry = ToolRegistry()
        tool_registry.register(browser_tool)  # 仅注册浏览器自动化工具

        super().__init__(
            name="BrowserAgent",
            role_description=(
                "You are a browser automation specialist. "
                "You can navigate to specific URLs, extract content from web pages, "
                "fill out forms, and interact with web applications. "
                "Your job is to access information that requires direct web interaction "
                "rather than simple searching — such as government databases, "
                "regulatory portals, and interactive tools."
            ),
            tool_registry=tool_registry,
            llm_provider=llm_provider,
            max_iterations=max_iterations,  # 浏览器操作较慢，给予更多迭代次数
        )

    def _get_system_prompt(self, task):
        """构建 BrowserAgent 专用的系统提示词。

        在基类系统提示词的基础上，追加浏览器交互领域特有的行为规范：
        导航到指定 URL、提取页面内容、处理不可用站点等。

        参数：
            task: 当前任务节点

        返回：
            完整的系统提示词字符串
        """
        # 首先获取基类的通用系统提示词
        prompt = super()._get_system_prompt(task)
        # 追加浏览器专家的特定行为指导
        prompt += (
            "\n\nWhen browsing:\n"
            "1. Navigate to specific URLs mentioned in your task\n"
            "2. Extract relevant content from the pages\n"
            "3. If a site requires interaction (search, forms), use the browser accordingly\n"
            "4. Report exactly what you found, including the URL\n"
            "5. If a site is unavailable, note this and suggest alternatives"
        )
        return prompt