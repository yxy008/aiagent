"""提供者工厂模块 —— 根据配置创建 LLMProvider 实例。

该模块通过工厂函数 create_provider 读取应用配置，
根据配置中的 llm.provider 字段判断使用哪个 LLM 提供者，
并返回对应的提供者实例。
"""

import os  # 导入 os 模块，用于读取环境变量

from src.config.settings import Settings  # 导入应用配置类
from src.llm.base import LLMProvider  # 导入抽象基类，作为工厂函数返回类型
from src.llm.openai_provider import OpenAIProvider  # OpenAI 兼容提供者（也用于 Azure 和 Ollama）
from src.llm.anthropic_provider import AnthropicProvider  # Anthropic 提供者


def create_provider(settings: Settings) -> LLMProvider:
    """根据应用配置创建对应的 LLM 提供者实例。

    读取配置中的 llm.provider 字段来判断使用哪个提供者，
    并从 llm_providers.<provider> 中读取对应的配置参数。
    同时支持通过环境变量覆盖配置，无需修改 YAML 文件。

    各提供者的环境变量：
    - OpenAI: OPENAI_BASE_URL 可覆盖 base_url
    - Anthropic: ANTHROPIC_BASE_URL 可覆盖 base_url
    - Azure: AZURE_OPENAI_ENDPOINT 可覆盖 endpoint
    - Ollama: OLLAMA_BASE_URL 可覆盖 base_url（默认 http://localhost:11434/v1）

    Args:
        settings: 应用配置对象，包含 llm_provider、llm_model 等字段

    Returns:
        LLMProvider: 对应提供者的实例

    Raises:
        ValueError: 当配置的 provider_name 不是已知提供者时抛出
    """
    provider_name = settings.llm_provider  # 从配置中读取提供者名称，如 "openai"、"anthropic" 等
    model = settings.llm_model  # 从配置中读取模型名称
    provider_config = settings.get(f"llm_providers.{provider_name}", {})  # 读取该提供者的详细配置，默认为空字典

    if provider_name == "openai":  # OpenAI 提供者
        return OpenAIProvider(
            model=model,  # 使用的模型名称
            base_url=os.getenv("OPENAI_BASE_URL") or provider_config.get("base_url"),  # 优先使用环境变量，否则用配置文件中的值
        )
    elif provider_name == "anthropic":  # Anthropic 提供者
        return AnthropicProvider(
            model=model,  # 使用的模型名称
            base_url=os.getenv("ANTHROPIC_BASE_URL") or provider_config.get("base_url"),  # 环境变量优先于配置文件
        )
    elif provider_name == "azure":  # Azure OpenAI 提供者（复用 OpenAIProvider）
        return OpenAIProvider(
            model=model,  # Azure 上的模型部署名称
            base_url=os.getenv("AZURE_OPENAI_ENDPOINT") or provider_config.get("endpoint"),  # Azure 端点 URL
        )
    elif provider_name == "ollama":  # Ollama 本地模型（兼容 OpenAI API）
        return OpenAIProvider(
            model=model,  # Ollama 中的模型名称
            base_url=os.getenv("OLLAMA_BASE_URL") or provider_config.get("base_url", "http://localhost:11434/v1"),  # 默认本地地址
        )
    else:  # 无法识别的提供者名称
        raise ValueError(f"Unknown LLM provider: {provider_name}")  # 抛出异常提示配置错误