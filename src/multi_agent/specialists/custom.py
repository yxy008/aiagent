"""CustomSpecialist —— 用户自定义专家 Agent 模板。
该文件在多智能体架构中的角色：
  提供一个灵活的模板，允许用户通过指定名称、角色描述和工具名称列表来
  创建自定义的 SpecialistAgent。通过 _KNOWN_TOOLS 映射表实现工具名的
  懒加载，无需手动创建 ToolRegistry。

使用示例：
    specialist = CustomSpecialist(
        name="MyAgent",
        role_description="You are a specialist in...",
        tool_names=["web_search", "calculator"],
        llm_provider=my_llm,
    )
"""

from src.multi_agent.specialist import SpecialistAgent
from src.tools.registry import ToolRegistry


# 已知工具名称到模块路径的映射表，用于懒加载（Lazy Import）
# 当用户通过工具名称引用时，自动从对应模块加载工具实例
_KNOWN_TOOLS = {
    "web_search": "src.tools.search.web_search",     # 网络搜索工具
    "calculator": "src.tools.calculator.calculator", # 数学计算工具
    "weather": "src.tools.weather.weather",          # 天气查询工具
    "stocks": "src.tools.stocks.stocks",             # 股票行情工具
    "browser": "src.tools.browser.browser_agent",    # 浏览器自动化工具
}


class CustomSpecialist(SpecialistAgent):
    """用户自定义专家 Agent —— 支持自定义工具组合和角色描述。

    继承自 SpecialistAgent，在初始化时通过 tool_names 列表
    懒加载对应的工具模块，构建专属的 ToolRegistry。

    属性：
        name:             Agent 自定义名称
        role_description: 用户定义的角色描述
        tool_names:       要加载的工具名称列表
        llm_provider:     LLM 提供者实例
        max_iterations:   ReAct 循环的最大迭代次数（默认 5）
    """

    def __init__(
        self,
        name: str,
        role_description: str,
        tool_names: list[str],  # 需要的工具名称列表，如 ["web_search", "calculator"]
        llm_provider,
        max_iterations: int = 5,
    ):
        # 创建工具注册表
        tool_registry = ToolRegistry()

        # 遍历请求的工具名称，从对应模块懒加载工具实例
        for tool_name in tool_names:
            if tool_name in _KNOWN_TOOLS:
                # 工具名称在已知映射表中 → 动态导入模块
                module_path = _KNOWN_TOOLS[tool_name]
                import importlib
                module = importlib.import_module(module_path)  # 懒加载：运行时导入

                # 按命名规范查找工具变量：{tool_name}_tool
                tool_var_name = f"{tool_name}_tool"
                if hasattr(module, tool_var_name):
                    # 直接匹配到命名规范的工具变量
                    tool_registry.register(getattr(module, tool_var_name))
                else:
                    # 命名不匹配时，遍历模块属性寻找以 _tool 结尾的变量
                    for attr_name in dir(module):
                        if attr_name.endswith("_tool"):
                            tool_registry.register(getattr(module, attr_name))
                            break  # 找到第一个就结束

        super().__init__(
            name=name,
            role_description=role_description,
            tool_registry=tool_registry,
            llm_provider=llm_provider,
            max_iterations=max_iterations,
        )