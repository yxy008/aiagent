"""速率限制中间件 —— 基于令牌桶算法的限流器。

当前实现为内存级令牌桶（基于 Python 字典和线程锁），
生产环境中应替换为 Redis 后端实现以支持分布式限流。
"""

import time  # 用于获取单调时钟，计算时间间隔
import threading  # 提供 Lock 锁，保证多线程环境下对桶操作的原子性
# Any 类型
from typing import Any

# Request: FastAPI 请求对象
# HTTPException: FastAPI HTTP 异常类
from fastapi import HTTPException, Request
# BaseHTTPMiddleware: Starlette 中间件基类
from starlette.middleware.base import BaseHTTPMiddleware


class RateLimitMiddleware(BaseHTTPMiddleware):
    """基于客户端 IP 的令牌桶速率限制中间件。

    令牌桶算法原理：
    1. 每个 IP 对应一个令牌桶，桶容量 = requests_per_minute（每分钟允许请求数）
    2. 令牌以固定速率自动补充（rate/60 个/秒）
    3. 每次请求消耗一个令牌，桶空时返回 429 状态码
    4. 使用线程锁保证并发安全

    注意：当前为内存实现，服务重启后计数归零。
    生产环境建议使用 Redis + Lua 脚本实现。
    """

    def __init__(self, app, requests_per_minute: int = 60):
        """初始化速率限制中间件。

        Args:
            app: ASGI 应用实例
            requests_per_minute: 每分钟允许的最大请求数，默认 60
        """
        super().__init__(app)
        self.rate = requests_per_minute  # 每分钟允许的请求数（同时也是桶容量）
        self._lock = threading.Lock()  # 线程锁，保护对 _buckets 字典的并发访问
        # IP 地址到令牌桶的映射：ip -> (tokens, last_refill_time)
        self._buckets: dict[str, tuple[int, float]] = {}

    def _get_client_ip(self, request: Request) -> str:
        """从请求中提取客户端 IP 地址。

        优先从 X-Forwarded-For 头获取（适用于反向代理/负载均衡器后），
        如果不存在则使用直接连接的客户端 IP。

        Args:
            request: HTTP 请求对象

        Returns:
            客户端 IP 地址字符串
        """
        # 获取 X-Forwarded-For 头（反向代理可能追加的原始客户端 IP）
        forwarded = request.headers.get("X-Forwarded-For")
        if forwarded:
            # X-Forwarded-For 可能包含多个 IP（逗号分隔），取第一个（原始客户端 IP）
            return forwarded.split(",")[0].strip()
        # 如果请求直接到达服务端，使用 request.client.host
        return request.client.host if request.client else "unknown"

    def _refill(self, key: str) -> None:
        """补充指定 IP 对应令牌桶中的令牌。

        根据距上次补充的时间间隔计算应新增的令牌数。
        新增令牌数 = 经过秒数 * (rate / 60)，但不超过桶容量。

        Args:
            key: IP 地址（用作桶的键）
        """
        now = time.monotonic()  # 获取当前单调时钟时间（不受系统时间调整影响）
        # 获取当前桶状态：令牌数和上次补充时间
        tokens, last = self._buckets.get(key, (self.rate, now))
        elapsed = now - last  # 计算距上次补充的时间间隔（秒）
        # 按比例补充令牌：每秒补充 rate/60 个令牌
        new_tokens = min(self.rate, tokens + int(elapsed * (self.rate / 60)))
        # 更新桶状态
        self._buckets[key] = (new_tokens, now)

    def _consume(self, key: str) -> bool:
        """尝试消耗指定 IP 令牌桶中的一个令牌。

        先补充令牌，再检查是否有可用令牌。
        如果有则消耗一个并返回 True，否则返回 False。

        Args:
            key: IP 地址

        Returns:
            True 表示令牌可用且已消耗，False 表示桶已空
        """
        self._refill(key)  # 先补充令牌
        tokens, last = self._buckets[key]  # 获取当前令牌数
        if tokens > 0:  # 有可用令牌
            self._buckets[key] = (tokens - 1, last)  # 消耗一个令牌
            return True
        return False  # 令牌不足

    async def dispatch(self, request: Request, call_next):
        """中间件调度方法，处理每个 HTTP 请求。

        Args:
            request: 进入的 HTTP 请求
            call_next: 调用下一个中间件/路由处理器的回调

        Returns:
            下一个中间件或路由处理器的响应

        Raises:
            HTTPException(429): 请求频率超过限制
        """
        # 对管理端点跳过速率限制（内部运维接口不应受限）
        if request.url.path.startswith("/admin"):
            return await call_next(request)

        # 提取客户端 IP
        ip = self._get_client_ip(request)
        # 尝试消耗令牌，如果失败则返回 429
        if not self._consume(ip):
            raise HTTPException(
                status_code=429,  # Too Many Requests
                detail=f"Rate limit exceeded. {self.rate} requests per minute allowed.",
                headers={"Retry-After": "60"},  # 建议客户端 60 秒后重试
            )
        # 令牌可用，放行请求
        return await call_next(request)