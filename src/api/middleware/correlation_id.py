"""关联 ID（Correlation ID）中间件。

为每个 HTTP 请求自动注入唯一的 X-Request-ID，并将其同时写入请求状态和响应头，
方便在分布式日志系统中追踪完整的请求链路。
"""

import uuid  # 用于生成全局唯一的请求 ID（UUID v4）

# BaseHTTPMiddleware: Starlette 中间件基类
from starlette.middleware.base import BaseHTTPMiddleware
# Request: Starlette 请求类
from starlette.requests import Request


class CorrelationIDMiddleware(BaseHTTPMiddleware):
    """为每个请求和响应附加唯一的 X-Request-ID。

    工作原理：
    1. 检查请求头是否已包含 X-Request-ID（来自上游服务/网关）
    2. 如果不存在，生成新的 UUID v4 作为请求 ID
    3. 将 request_id 写入 request.state，供下游代码（如日志）使用
    4. 在响应头中返回 X-Request-ID，便于客户端追踪

    这确保了每个请求在日志系统中都有唯一标识，
    结合 structlog 可以将同一请求的所有日志关联起来。
    """

    async def dispatch(self, request: Request, call_next):
        """中间件调度方法。

        Args:
            request: 进入的 HTTP 请求
            call_next: 下一个中间件/路由处理器的调用回调

        Returns:
            附加了 X-Request-ID 响应头的响应对象
        """
        # 如果请求头中已存在 X-Request-ID（由上游网关或客户端传入），则复用；
        # 否则生成新的 UUID v4 作为请求 ID
        request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
        # 将 request_id 挂载到 request.state 上，供下游处理器和日志记录器使用
        request.state.request_id = request_id
        # 调用下游处理器
        response = await call_next(request)
        # 在响应头中返回 X-Request-ID，便于客户端或下游服务追踪
        response.headers["X-Request-ID"] = request_id
        return response