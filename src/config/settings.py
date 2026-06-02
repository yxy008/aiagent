"""配置加载模块 — 从 YAML 文件分层加载配置，并通过环境变量进行覆盖。

配置加载优先级（从低到高）：
1. config/default.yaml — 默认配置
2. config/{env}.yaml — 环境特定配置（如 development.yaml）
3. 环境变量（AIAGENT_ 前缀）— 运行时覆盖
"""

import os
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv  # 加载 .env 文件中的环境变量
from pydantic import BaseModel  # 提供类型安全的配置模型基类


class Settings(BaseModel):
    """类型化的配置类，从 YAML 文件加载并通过环境变量覆盖。

    使用 Pydantic BaseModel 提供类型验证和属性访问。
    """

    raw: dict[str, Any] = {}  # 存储原始配置字典（合并后的完整配置）

    @classmethod
    def load(cls, env: str | None = None) -> "Settings":
        """从分层 YAML 文件和环境变量加载配置。

        参数:
            env: 环境名称（如 "development"、"production"）。
                 如果为 None，则从环境变量 AIAGENT_ENV 读取，默认为 "development"。

        返回:
            包含完整配置的 Settings 实例。

        加载顺序：
            1. 加载 config/default.yaml 作为基础配置
            2. 加载 config/{env}.yaml 对环境配置进行深度合并
            3. 应用 AIAGENT_ 前缀的环境变量覆盖
        """
        load_dotenv()  # 加载项目根目录 .env 文件中的环境变量

        # 定位 config 目录（相对于当前文件向上三级：config -> src -> aiagent）
        config_dir = Path(__file__).parent.parent.parent / "config"
        merged: dict[str, Any] = {}  # 存储合并后的配置

        # 第一层：加载默认配置
        default_path = config_dir / "default.yaml"
        if default_path.exists():
            with open(default_path, encoding="utf-8") as f:
                merged = yaml.safe_load(f) or {}  # safe_load 防止 YAML 注入攻击

        # 第二层：加载环境特定配置并深度合并
        env_name = env or os.getenv("AIAGENT_ENV", "development")  # 确定当前运行环境
        env_path = config_dir / f"{env_name}.yaml"
        if env_path.exists():
            with open(env_path, encoding="utf-8") as f:
                env_data = yaml.safe_load(f) or {}
                _deep_merge(merged, env_data)  # 递归合并，环境配置覆盖默认值

        # 第三层：应用环境变量覆盖（最高优先级）
        _apply_env_overrides(merged)

        return cls(raw=merged)  # 创建 Settings 实例

    def __getitem__(self, key: str) -> Any:
        """字典式访问顶层配置键（如 settings["llm"]）。"""
        return self.raw[key]

    def get(self, key: str, default: Any = None) -> Any:
        """通过点分隔路径获取嵌套配置值。

        参数:
            key: 点分隔的配置路径，如 "llm.model" 访问 raw["llm"]["model"]
            default: 当路径不存在时返回的默认值

        返回:
            配置值，如果路径中任何层级不存在则返回 default。
        """
        keys = key.split(".")  # 将 "llm.model" 拆分为 ["llm", "model"]
        value = self.raw
        for k in keys:
            if isinstance(value, dict):
                value = value.get(k)  # 逐层向下查找
            else:
                return default  # 中间层级不是 dict，返回默认值
            if value is None:
                return default  # 键存在但值为 None，也返回默认值
        return value

    # ---- 便捷属性：通过 get 方法访问常用配置项 ----

    @property
    def llm_provider(self) -> str:
        """LLM 提供商名称（如 "openai"、"anthropic"），默认 "openai"。"""
        return self.get("llm.provider", "openai")

    @property
    def llm_model(self) -> str:
        """LLM 模型名称，默认 "gpt-4o"。"""
        return self.get("llm.model", "gpt-4o")

    @property
    def llm_temperature(self) -> float:
        """LLM 温度参数（控制输出随机性），默认 0.1。"""
        return self.get("llm.temperature", 0.1)

    @property
    def llm_max_tokens(self) -> int:
        """LLM 最大输出 token 数，默认 4096。"""
        return self.get("llm.max_tokens", 4096)

    @property
    def max_iterations(self) -> int:
        """Agent 最大迭代次数限制，默认 10。"""
        return self.get("agent.max_iterations", 10)

    @property
    def loop_timeout(self) -> int:
        """Agent 循环超时时间（秒），默认 120。"""
        return self.get("agent.loop_timeout_seconds", 120)


def _deep_merge(base: dict, override: dict) -> None:
    """将 override 字典递归合并到 base 字典中（原地修改）。

    对于嵌套字典会递归合并，非字典值直接覆盖。这确保了环境特定配置
    可以部分覆盖默认配置中的嵌套结构。

    参数:
        base: 基础配置字典（会被原地修改）
        override: 要合并的覆盖配置字典
    """
    for key, value in override.items():
        # 如果两边都是 dict，递归合并；否则直接覆盖
        if key in base and isinstance(base[key], dict) and isinstance(value, dict):
            _deep_merge(base[key], value)  # 递归合并嵌套字典
        else:
            base[key] = value  # 标量值或类型不匹配时直接覆盖


def _apply_env_overrides(config: dict, prefix: str = "AIAGENT_") -> None:
    """将匹配前缀的环境变量应用到配置字典中。

    环境变量映射规则：
        AIAGENT_LLM_MODEL -> config["llm"]["model"]
        AIAGENT_AGENT_MAX_ITERATIONS -> config["agent"]["max_iterations"]
        使用双下划线 __ 分隔带下划线的嵌套键，例如：
        AIAGENT_LLM__MAX_TOKENS -> config["llm"]["max_tokens"]

    参数:
        config: 配置字典（会被原地修改）
        prefix: 环境变量前缀，默认 "AIAGENT_"
    """
    for env_key, env_val in os.environ.items():
        if not env_key.startswith(prefix):
            continue  # 跳过不匹配前缀的环境变量

        # 去除前缀（如 "AIAGENT_LLM_MODEL" -> "llm_model"）
        key_path = env_key[len(prefix):].lower()

        # 优先使用双下划线 __ 作为嵌套分隔符（用于包含下划线的键名）
        keys = key_path.split("__")
        if len(keys) == 1:
            # 没有双下划线时，使用单下划线分隔
            keys = key_path.split("_")

        # 逐层导航到目标嵌套字典
        d = config
        for i, k in enumerate(keys[:-1]):
            if k not in d:
                d[k] = {}  # 中间层级不存在时自动创建
            d = d[k]

        # 获取最终键并类型转换
        final_key = keys[-1]
        existing = d.get(final_key)  # 获取已存在的值用于类型推断
        d[final_key] = _cast_env_value(env_val, existing)  # 根据已有值的类型进行转换


def _cast_env_value(value: str, existing: Any) -> Any:
    """将环境变量字符串值转换为与已有配置值匹配的类型。

    环境变量的值始终是字符串，需要根据配置文件中已存在的值类型
    进行适当转换。

    参数:
        value: 环境变量的原始字符串值
        existing: 配置文件中已存在的对应值（用于类型推断）

    返回:
        转换后的值，类型与 existing 一致。如果 existing 为 None，返回原始字符串。
    """
    if existing is None:
        return value  # 无已有值，保持字符串

    if isinstance(existing, bool):
        # 布尔值：支持 "true"、"1"、"yes" 及其大小写变体
        return value.lower() in ("true", "1", "yes")

    if isinstance(existing, int):
        return int(value)  # 整数转换

    if isinstance(existing, float):
        return float(value)  # 浮点数转换

    if isinstance(existing, list):
        # 列表：按逗号分隔，去除每个元素的首尾空白
        return [item.strip() for item in value.split(",")]

    return value  # 其他类型保持字符串


# 全局 Settings 实例 — 在启动时通过 init_settings() 初始化
settings: Settings | None = None


def get_settings() -> Settings:
    """获取全局 Settings 实例（单例模式）。

    如果尚未初始化，会自动调用 Settings.load() 进行懒加载。
    通常在应用启动时通过 init_settings() 显式初始化。

    返回:
        全局 Settings 实例。
    """
    global settings
    if settings is None:
        settings = Settings.load()  # 懒加载：首次访问时自动初始化
    return settings


def init_settings(env: str | None = None) -> Settings:
    """初始化全局 Settings（应在应用启动时调用一次）。

    参数:
        env: 环境名称，如 "development"、"production"。
             如果为 None，从 AIAGENT_ENV 环境变量读取。

    返回:
        初始化后的 Settings 实例。
    """
    global settings
    settings = Settings.load(env)  # 按指定环境加载配置
    return settings