"""WebSocket 双向通信处理器。

支持客户端与服务端之间的双向实时通信，适用于浏览器自动化等需要
用户在 Agent 执行过程中介入的场景（如"停下，我看到问题了，让我接管"）。
"""

# WebSocket: FastAPI 的 WebSocket 连接类
# WebSocketDisconnect: WebSocket 断开连接的异常类型
# APIRouter: 路由分组器
from fastapi import WebSocket, WebSocketDisconnect, APIRouter

# structlog: 结构化日志库
import structlog

# 创建模块级别的结构化日志记录器
logger = structlog.get_logger(__name__)

# 创建 WebSocket 专用路由
router = APIRouter()


@router.websocket("/ws/{session_id}")
async def websocket_agent(websocket: WebSocket, session_id: str):
    """处理 WebSocket 双向通信的 Agent 交互端点。

    客户端通过此 WebSocket 连接与 Agent 进行实时双向通信。
    通信协议：
        客户端 → 服务端: JSON {"type": "message"|"stop", "content": "..."}
        服务端 → 客户端: JSON {"type": "start"|"response"|"error"|"stopped", ...}

    特别适用于浏览器自动化场景，允许用户中途介入 Agent 的执行流程。

    Args:
        websocket: FastAPI WebSocket 连接实例
        session_id: 会话 ID（URL 路径参数），用于关联多个消息到同一会话
    """
    # 接受 WebSocket 连接
    await websocket.accept()
    # 记录连接成功日志
    logger.info("websocket.connected", session_id=session_id)

    try:
        # 从 FastAPI app.state 中获取 AgentRuntime 实例
        # websocket.app.state 即 FastAPI 的 app.state
        agent = websocket.app.state.agent

        # 持续循环，等待客户端发送消息
        while True:
            # 接收客户端发送的文本消息（阻塞等待）
            raw = await websocket.receive_text()
            import json  # JSON 解析库
            try:
                data = json.loads(raw)  # 尝试将接收到的文本解析为 JSON
            except json.JSONDecodeError:
                # JSON 解析失败，返回错误消息但不中断连接
                await websocket.send_json({"type": "error", "message": "Invalid JSON"})
                continue  # 继续等待下一条消息

            # 解析消息类型和内容
            msg_type = data.get("type", "message")  # 消息类型，默认为 "message"
            content = data.get("content", "")  # 消息内容

            # 如果客户端发送 "stop" 命令，结束当前会话
            if msg_type == "stop":
                await websocket.send_json({"type": "stopped", "session_id": session_id})
                break  # 退出消息循环

            # 处理普通消息：非空且类型为 "message"
            if msg_type == "message" and content:
                # 通知客户端 Agent 开始处理
                await websocket.send_json({"type": "start", "session_id": session_id})

                try:
                    # 调用 Agent 的 chat 方法进行推理
                    result = await agent.chat(content, session_id=session_id)
                    # 返回完整的推理结果
                    await websocket.send_json({
                        "type": "response",
                        "session_id": result["session_id"],
                        "response": result["response"],  # Agent 的文本回复
                        "iterations": result["iterations"],  # ReAct 循环迭代次数
                        "tool_calls": result.get("tool_calls", []),  # 工具调用记录
                    })
                except Exception as e:
                    # Agent 推理异常，发送错误消息
                    await websocket.send_json({"type": "error", "message": str(e)})

    except WebSocketDisconnect:
        # 客户端主动断开连接时记录日志
        logger.info("websocket.disconnected", session_id=session_id)
    except Exception as e:
        # 其他未预期的异常
        logger.error("websocket.error", error=str(e), session_id=session_id)
        try:
            # 尝试向客户端发送错误消息（连接可能已断开）
            await websocket.send_json({"type": "error", "message": str(e)})
        except Exception:
            # 如果发送也失败了（连接已断开），则静默忽略
            pass