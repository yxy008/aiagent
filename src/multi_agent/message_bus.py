"""MessageBus —— Agent 到 Agent 的结构化通信。
该文件在多智能体架构中的角色：
  提供 Agent 间异步消息传递的基础设施（发布-订阅模式）。
  防止 Agent 之间的非受控自由文本对话，每条消息都有清晰的
  类型标签和机器可读的负载数据。

通过结构化的 MessageType 枚举，确保 Agent 间的通信：
- 明确消息意图（任务分配、结果上报、错误告警等）
- 支持点对点通信（指定 receiver）和广播
- 通过 asyncio.Queue 实现异步非阻塞消息传递
"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class MessageType(str, Enum):
    """Agent 间结构化消息的类型枚举。

    每种消息类型定义了特定的通信语义和方向：
    """

    TASK_ASSIGNMENT = "task_assignment"       # Supervisor → Specialist：分配任务
    TASK_RESULT = "task_result"               # Specialist → Supervisor：上报任务结果
    TASK_QUERY = "task_query"                 # Specialist → Supervisor：请求任务澄清
    CONTEXT_REQUEST = "context_request"       # Specialist → Specialist：请求其他专家数据
    CONTEXT_RESPONSE = "context_response"     # Specialist → Specialist：响应数据请求
    PROGRESS_UPDATE = "progress_update"       # 任意 Agent → Supervisor：进度更新
    ERROR_ALERT = "error_alert"               # Specialist → Supervisor：错误告警
    CANCEL_TASK = "cancel_task"               # Supervisor → Specialist：取消任务
    HEARTBEAT = "heartbeat"                   # 任意 Agent → 任意 Agent：心跳保活


@dataclass
class AgentMessage:
    """Agent 间的结构化消息。

    每条消息包含：
    - 唯一标识符（用于链路追踪和回复关联）
    - 消息类型（定义通信意图）
    - 发送方和接收方（支持点对点和广播）
    - 关联的任务 ID（用于上下文关联）
    - 人类可读内容和机器可读负载

    属性：
        id:          消息唯一 ID（12 位十六进制随机字符串）
        msg_type:    消息类型（定义通信目的）
        sender:      发送方 Agent 名称
        receiver:    接收方 Agent 名称（或 "supervisor"、"broadcast"）
        task_id:     关联的任务 ID
        content:     人类可读的消息内容
        payload:     机器可读的结构化数据负载
        timestamp:   消息创建时间戳（UTC ISO 格式）
        in_reply_to: 此消息所回复的消息 ID（用于消息链追踪）
    """

    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])  # 生成 12 位短 ID
    msg_type: MessageType = MessageType.TASK_ASSIGNMENT  # 默认类型：任务分配
    sender: str = ""                     # 发送方 Agent 名称
    receiver: str = ""                   # 接收方 Agent 名称（"supervisor"、"broadcast" 或具体名称）
    task_id: str = ""                    # 关联的任务 ID，用于上下文关联
    content: str = ""                    # 人类可读的内容文本
    payload: dict[str, Any] = field(default_factory=dict)  # 机器可读的结构化数据
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())  # UTC 时间戳
    in_reply_to: str = ""                # 回复的消息 ID（空表示不是回复）

    def to_dict(self) -> dict[str, Any]:
        """将消息序列化为字典格式。

        用于日志记录、持久化存储或跨进程传输。

        返回：
            包含所有消息字段的字典
        """
        return {
            "id": self.id,
            "msg_type": self.msg_type.value,  # 枚举值转为字符串
            "sender": self.sender,
            "receiver": self.receiver,
            "task_id": self.task_id,
            "content": self.content,
            "payload": self.payload,
            "timestamp": self.timestamp,
            "in_reply_to": self.in_reply_to,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AgentMessage":
        """从字典反序列化创建 AgentMessage。

        用于从日志、数据库或外部系统恢复消息对象。

        参数：
            data: 包含消息字段的字典

        返回：
            反序列化的 AgentMessage 实例
        """
        return cls(
            id=data.get("id", ""),
            msg_type=MessageType(data.get("msg_type", "task_assignment")),  # 字符串转为枚举
            sender=data.get("sender", ""),
            receiver=data.get("receiver", ""),
            task_id=data.get("task_id", ""),
            content=data.get("content", ""),
            payload=data.get("payload", {}),
            timestamp=data.get("timestamp", ""),
            in_reply_to=data.get("in_reply_to", ""),
        )


class MessageBus:
    """基于异步发布-订阅模式的 Agent 间消息总线。

    核心设计：
    - 每个 Agent 通过 subscribe() 注册自己的消息队列
    - 发送方通过 publish() 将消息路由到接收方的队列
    - 接收方通过 receive() 从自己的队列中获取消息（非阻塞，带超时）
    - 所有消息自动记录到 _message_log 用于审计和回溯

    支持两种路由模式：
    1. 点对点：receiver 为具体 Agent 名称，消息只投递到该 Agent
    2. 广播：receiver 为 "broadcast"，消息投递到所有已订阅的 Agent（除发送方）

    属性：
        _subscriptions: Agent 名称 → asyncio.Queue 的映射
        _message_log:   所有已发送消息的历史记录列表
    """

    def __init__(self):
        self._subscriptions: dict[str, asyncio.Queue[AgentMessage]] = {}  # 订阅者队列映射
        self._message_log: list[AgentMessage] = []  # 消息历史日志

    def subscribe(self, agent_name: str) -> asyncio.Queue[AgentMessage]:
        """为 Agent 订阅消息总线以接收消息。

        如果 Agent 尚未订阅，则创建新的消息队列；
        如果已订阅，则返回现有队列（幂等操作）。

        参数：
            agent_name: 要订阅的 Agent 名称

        返回：
            该 Agent 的 asyncio.Queue 消息队列
        """
        if agent_name not in self._subscriptions:
            # 首次订阅 → 创建专用消息队列
            self._subscriptions[agent_name] = asyncio.Queue()
        return self._subscriptions[agent_name]

    async def publish(self, message: AgentMessage) -> None:
        """向指定接收方发布一条消息。

        路由逻辑：
        - 如果 receiver 是具体 Agent 名称且已订阅 → 点对点投递
        - 如果 receiver 是 "broadcast" → 广播到所有非发送方的订阅者
        - 所有消息同时记录到 _message_log

        参数：
            message: 要发送的 AgentMessage
        """
        # 记录到消息历史日志（用于审计和调试）
        self._message_log.append(message)

        # --- 路由 1：点对点投递 ---
        if message.receiver in self._subscriptions:
            await self._subscriptions[message.receiver].put(message)

        # --- 路由 2：广播模式 ---
        # 如果 receiver 为 "broadcast"，将消息投递到所有非发送方的订阅者
        if message.receiver == "broadcast":
            for name, queue in self._subscriptions.items():
                if name != message.sender:  # 不发给发送方自己
                    await queue.put(message)

    async def receive(self, agent_name: str, timeout: float = 0.5) -> AgentMessage | None:
        """为指定 Agent 接收一条消息（非阻塞，带超时）。

        使用 asyncio.wait_for 实现超时控制，如果超时则返回 None。
        这种非阻塞设计确保 Agent 不会因为等待消息而永久挂起。

        参数：
            agent_name: 接收方 Agent 名称
            timeout:    等待超时时间（秒），默认 0.5 秒

        返回：
            收到的 AgentMessage，如果超时或无消息则返回 None
        """
        if agent_name not in self._subscriptions:
            return None  # 未订阅 → 无法接收

        queue = self._subscriptions[agent_name]
        try:
            # 使用 wait_for 实现带超时的队列获取
            return await asyncio.wait_for(queue.get(), timeout=timeout)
        except asyncio.TimeoutError:
            return None  # 超时 → 无消息

    def message_count(self) -> int:
        """获取消息历史中的总消息数。

        返回：
            自总线启动以来已发布的消息总数
        """
        return len(self._message_log)