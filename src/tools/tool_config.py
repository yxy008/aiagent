"""工具启停配置持久化模块。

将工具的启用/禁用状态持久化到 config/tool_config.json 文件中，
与 YAML 配置中的 enabled 字段配合使用：
- YAML 配置决定工具是否 available（依赖 API Key 等）
- tool_config.json 决定 available 的工具是否被用户 enabled

工具最终注册条件: available=True AND enabled=True
"""

import json
from pathlib import Path
from typing import Any

import structlog

logger = structlog.get_logger(__name__)

_CONFIG_PATH = Path(__file__).parent.parent.parent / "config" / "tool_config.json"

# 所有内置工具的注册信息: name -> (tool_instance_var_name, yaml_config_key)
BUILTIN_TOOLS: dict[str, str] = {
    "calculator": "tools.calculator.enabled",
    "web_search": "tools.web_search.enabled",
    "weather": "tools.weather.enabled",
    "stocks": "tools.stocks.enabled",
    "browser": "tools.browser.enabled",
    "url_fetcher": "tools.url_fetcher.enabled",
    "summarizer": "tools.summarizer.enabled",
    "json_extractor": "tools.json_extractor.enabled",
    "comparison_engine": "tools.comparison_engine.enabled",
    "text_analyzer": "tools.text_analyzer.enabled",
    "consensus_checker": "tools.consensus_checker.enabled",
    "reasoning_validator": "tools.reasoning_validator.enabled",
    "unit_converter": "tools.unit_converter.enabled",
    "date_calculator": "tools.date_calculator.enabled",
    "translator": "tools.translator.enabled",
    "db_schema": "tools.database.enabled",
    "db_search": "tools.database.enabled",
    "db_query": "tools.database.enabled",
    "enterprise_systems": "tools.enterprise.enabled",
    "enterprise_call": "tools.enterprise.enabled",
    "log_search": "tools.log.enabled",
    "log_summary": "tools.log.enabled",
    "code_search": "tools.code.enabled",
    "code_read": "tools.code.enabled",
    "code_list": "tools.code.enabled",
    "file_read": "tools.file.enabled",
    "file_write": "tools.file.enabled",
}


def load_tool_config() -> dict[str, bool]:
    """从 JSON 文件加载工具启停配置。

    Returns:
        工具名 -> 是否启用的字典
    """
    if _CONFIG_PATH.exists():
        try:
            with open(_CONFIG_PATH, encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return {k: bool(v) for k, v in data.items() if k in BUILTIN_TOOLS}
        except (json.JSONDecodeError, OSError) as e:
            logger.warning("tool_config.load_failed", error=str(e))
    return {}


def save_tool_config(config: dict[str, bool]) -> None:
    """将工具启停配置保存到 JSON 文件。

    Args:
        config: 工具名 -> 是否启用的字典
    """
    _CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    filtered = {k: v for k, v in config.items() if k in BUILTIN_TOOLS}
    with open(_CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(filtered, f, indent=2, ensure_ascii=False)
    logger.info("tool_config.saved", path=str(_CONFIG_PATH), count=len(filtered))


def init_tool_config_from_yaml(settings: Any) -> dict[str, bool]:
    """根据 YAML 配置初始化工具启停配置。

    如果 tool_config.json 已存在，则读取并合并；
    如果不存在，则从 YAML 配置生成初始配置。

    Args:
        settings: Settings 实例，用于读取 YAML 配置

    Returns:
        完整的工具启停配置字典
    """
    existing = load_tool_config()
    config: dict[str, bool] = {}

    for tool_name, yaml_key in BUILTIN_TOOLS.items():
        if tool_name in existing:
            config[tool_name] = existing[tool_name]
        else:
            config[tool_name] = settings.get(yaml_key, True)

    save_tool_config(config)
    return config


def get_available_tools(settings: Any) -> dict[str, bool]:
    """获取所有工具的 available 状态（基于 YAML 配置）。

    Args:
        settings: Settings 实例

    Returns:
        工具名 -> 是否可用的字典
    """
    available: dict[str, bool] = {}
    seen_keys: dict[str, bool] = {}

    for tool_name, yaml_key in BUILTIN_TOOLS.items():
        if yaml_key not in seen_keys:
            seen_keys[yaml_key] = settings.get(yaml_key, True)
        available[tool_name] = seen_keys[yaml_key]

    return available
