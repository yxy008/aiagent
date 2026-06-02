"""MCP（Model Context Protocol）共享类型定义模块。

本文件定义了 MCP 协议栈中所有共享的核心数据类型，是整个 MCP 模块的类型基础。
包含以下核心类型：
- Implementation: 服务器/客户端的实现元数据（名称+版本）
- Capabilities: 能力声明，在初始化握手阶段协商
- MCPTool: 工具定义，描述一个可被调用的远程工具
- ToolResult: 工具调用结果
- ResourceContent: 资源读取内容
- Resource: 资源定义，描述服务器暴露的数据源
- Prompt: 提示模板定义

这些类型在 Server 端作为数据模型，在 Client 端作为解析结果，
通过 to_dict/from_dict 方法实现与 JSON-RPC 消息的序列化/反序列化。
"""

from typing import Any


class Implementation:
    """服务器/客户端实现元数据，在初始化握手阶段发送给对方。

    包含 name（名称）和 version（版本号）两个字段，
    用于标识 MCP 协议通信双方的实现信息。
    """

    name: str  # 实现名称，如 "aiagent-server" 或 "aiagent-client"
    version: str  # 语义化版本号，默认 "1.0.0"

    def __init__(self, name: str, version: str = "1.0.0"):
        """初始化实现元数据。

        Args:
            name: 实现名称标识
            version: 版本号字符串，默认为 "1.0.0"
        """
        self.name = name
        self.version = version

    def to_dict(self) -> dict[str, str]:
        """序列化为字典，用于 JSON-RPC 消息体。

        Returns:
            包含 name 和 version 键的字典
        """
        return {"name": self.name, "version": self.version}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Implementation":
        """从字典反序列化创建实例。

        Args:
            data: 包含 name 和 version 的字典（version 可选，默认 "0.0.0"）

        Returns:
            Implementation 实例
        """
        return cls(name=data.get("name", "unknown"), version=data.get("version", "0.0.0"))


class Capabilities:
    """服务器或客户端的能力声明，在初始化握手阶段协商。

    当前支持四种标准能力：
    - tools: 工具调用能力
    - resources: 资源访问能力
    - prompts: 提示模板能力
    - logging: 日志能力

    以及 experimental 实验性扩展能力。
    能力声明为布尔值，True 表示支持该能力。
    """

    def __init__(
        self,
        tools: bool = False,  # 是否支持工具调用
        resources: bool = False,  # 是否支持资源访问
        prompts: bool = False,  # 是否支持提示模板
        logging: bool = False,  # 是否支持日志
        experimental: dict[str, Any] | None = None,  # 实验性扩展能力
    ):
        self.tools = tools
        self.resources = resources
        self.prompts = prompts
        self.logging = logging
        self.experimental = experimental or {}  # 确保不为 None，用空字典兜底

    def to_dict(self) -> dict[str, Any]:
        """序列化为 MCP 协议格式的字典。

        只有为 True 的能力才会出现在结果中；
        experimental 字段只有非空时才包含。

        Returns:
            能力字典，如 {"tools": {}, "resources": {}}
        """
        result: dict[str, Any] = {}
        if self.tools:
            result["tools"] = {}  # MCP 协议中能力值为对象（可包含子能力）
        if self.resources:
            result["resources"] = {}
        if self.prompts:
            result["prompts"] = {}
        if self.logging:
            result["logging"] = {}
        if self.experimental:  # 仅当有实验性能力时才序列化
            result["experimental"] = self.experimental
        return result

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "Capabilities":
        """从 MCP 协议格式的字典反序列化。

        通过检查 key 是否在字典中来判断能力是否支持。

        Args:
            data: 能力字典，可为 None（返回默认空能力）

        Returns:
            Capabilities 实例
        """
        if not data:  # 空数据表示对方没有声明任何能力
            return cls()
        return cls(
            tools="tools" in data,
            resources="resources" in data,
            prompts="prompts" in data,
            logging="logging" in data,
            experimental=data.get("experimental"),
        )


class MCPTool:
    """MCP 服务器暴露的工具定义。

    描述了工具的元数据：名称、描述、输入参数 JSON Schema 和注解。
    客户端通过 tools/list 获取工具列表，通过 tools/call 调用具体工具。
    """

    def __init__(
        self,
        name: str,  # 工具唯一名称标识
        description: str,  # 工具功能描述
        input_schema: dict[str, Any] | None = None,  # 输入参数的 JSON Schema 定义
        annotations: dict[str, Any] | None = None,  # 工具注解（如标题、只读标示等）
    ):
        self.name = name
        self.description = description
        # 如果没有提供 input_schema，使用默认的空对象 schema
        self.input_schema = input_schema or {"type": "object", "properties": {}}
        self.annotations = annotations or {}  # 确保不为 None

    def to_dict(self) -> dict[str, Any]:
        """序列化为 MCP 协议格式的字典。

        annotations 字段只有非空时才包含，遵循 MCP 协议规范。

        Returns:
            工具定义字典
        """
        result: dict[str, Any] = {
            "name": self.name,
            "description": self.description,
            "inputSchema": self.input_schema,  # MCP 协议使用 camelCase
        }
        if self.annotations:  # 仅当注解非空时才序列化
            result["annotations"] = self.annotations
        return result

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "MCPTool":
        """从 MCP 协议格式的字典反序列化工具定义。

        Args:
            data: 工具定义字典，必须包含 "name" 键

        Returns:
            MCPTool 实例
        """
        return cls(
            name=data["name"],  # name 是必填字段
            description=data.get("description", ""),  # description 可选，默认为空
            input_schema=data.get("inputSchema", {"type": "object", "properties": {}}),
            annotations=data.get("annotations"),
        )


class ToolResult:
    """工具调用（tools/call）的返回结果。

    包含两部分：
    - content: 内容列表，每个元素可以是 text、image 等类型
    - is_error: 是否表示错误结果

    提供 text() 和 error() 两个便捷工厂方法快速创建结果。
    """

    def __init__(
        self,
        content: list[dict[str, Any]],  # 内容块列表，每块含 type 和具体内容
        is_error: bool = False,  # 是否为错误结果
    ):
        self.content = content
        self.is_error = is_error

    def to_dict(self) -> dict[str, Any]:
        """序列化为 MCP 协议格式的字典。

        返回的字典使用 camelCase 键名（isError）以匹配 MCP 规范。

        Returns:
            包含 content 和 isError 的字典
        """
        return {
            "content": self.content,
            "isError": self.is_error,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ToolResult":
        """从 MCP 协议格式的字典反序列化工具结果。

        Args:
            data: 包含 content 和 isError 的字典

        Returns:
            ToolResult 实例
        """
        return cls(
            content=data.get("content", []),
            is_error=data.get("isError", False),
        )

    @classmethod
    def text(cls, text: str) -> "ToolResult":
        """便捷工厂方法：创建纯文本成功结果。

        Args:
            text: 文本内容

        Returns:
            包含单个文本内容块的 ToolResult
        """
        return cls(content=[{"type": "text", "text": text}])

    @classmethod
    def error(cls, message: str) -> "ToolResult":
        """便捷工厂方法：创建错误结果。

        Args:
            message: 错误消息文本

        Returns:
            标记为错误的 ToolResult
        """
        return cls(content=[{"type": "text", "text": message}], is_error=True)


class ResourceContent:
    """资源读取（resources/read）返回的内容。

    包含资源的 URI、MIME 类型和文本内容。
    """

    def __init__(self, uri: str, mime_type: str = "text/plain", text: str = ""):
        """初始化资源内容。

        Args:
            uri: 资源唯一标识符
            mime_type: MIME 类型，默认 "text/plain"
            text: 资源文本内容
        """
        self.uri = uri
        self.mime_type = mime_type
        self.text = text

    def to_dict(self) -> dict[str, Any]:
        """序列化为 MCP 协议格式的字典（使用 camelCase 键名）。

        Returns:
            包含 uri、mimeType 和 text 的字典
        """
        return {"uri": self.uri, "mimeType": self.mime_type, "text": self.text}


class Resource:
    """资源定义 — 描述服务器暴露的命名数据源。

    每个资源有唯一的 URI 标识、可读名称、描述和 MIME 类型。
    客户端通过 resources/list 发现资源，通过 resources/read 读取内容。
    """

    def __init__(self, uri: str, name: str, description: str = "", mime_type: str = "text/plain"):
        """初始化资源定义。

        Args:
            uri: 资源唯一标识符（如 "config://app"）
            name: 资源可读名称
            description: 资源描述信息
            mime_type: MIME 类型，默认 "text/plain"
        """
        self.uri = uri
        self.name = name
        self.description = description
        self.mime_type = mime_type

    def to_dict(self) -> dict[str, Any]:
        """序列化为 MCP 协议格式的字典（使用 camelCase 键名）。

        Returns:
            资源定义字典
        """
        return {
            "uri": self.uri,
            "name": self.name,
            "description": self.description,
            "mimeType": self.mime_type,
        }


class Prompt:
    """提示模板定义 — 服务器暴露的提示模板。

    每个 Prompt 有名称、描述和参数列表（JSON Schema 格式）。
    客户端通过 prompts/list 发现模板，通过 prompts/get 获取具体提示内容。
    """

    def __init__(
        self,
        name: str,  # 提示模板名称
        description: str = "",  # 模板描述
        arguments: list[dict[str, Any]] | None = None,  # 模板参数列表（JSON Schema 格式）
    ):
        self.name = name
        self.description = description
        self.arguments = arguments or []  # 确保不为 None，用空列表兜底

    def to_dict(self) -> dict[str, Any]:
        """序列化为 MCP 协议格式的字典。

        Returns:
            提示模板定义字典
        """
        return {
            "name": self.name,
            "description": self.description,
            "arguments": self.arguments,
        }