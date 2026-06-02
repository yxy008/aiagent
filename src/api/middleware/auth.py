"""API Key 认证中间件。

负责验证请求中的 API 密钥，支持通过 HTTP Header（X-API-Key 或 Authorization Bearer）
传递密钥。使用恒定时间比较防止时序攻击。

生产环境中建议使用数据库存储 API Key 哈希和权限范围，
开发环境中使用环境变量配置单一 API Key。
"""

# hashlib/hmac: 用于安全的哈希比较（hmac.compare_digest 实现恒定时间比较）
import hashlib
import hmac
import os
# Any 类型，用于类型标注
from typing import Any

# Request: FastAPI 请求对象
# HTTPException: FastAPI HTTP 异常类
from fastapi import Request, HTTPException
# BaseHTTPMiddleware: Starlette 中间件基类
from starlette.middleware.base import BaseHTTPMiddleware


class APIKeyMiddleware(BaseHTTPMiddleware):
    """API Key 认证中间件。

    从请求头 X-API-Key 或 Authorization: Bearer <key> 中提取 API Key，
    与配置中的密钥进行安全比较验证。

    跳过的路径：/admin/health、/docs、/openapi.json、/redoc（无需认证）。
    如果未配置 API Key（开发模式），则允许所有请求通过。
    """

    # 不需要认证的路径集合（健康检查、API 文档等公开端点）
    SKIP_PATHS = {"/admin/health", "/docs", "/openapi.json", "/redoc"}

    def __init__(self, app, api_key: str | None = None):
        """初始化 API Key 中间件。

        Args:
            app: ASGI 应用实例
            api_key: API 密钥。如果为 None，则从环境变量 AIAGENT_API_KEY 读取
        """
        super().__init__(app)
        # 优先使用传入的 api_key，否则从环境变量获取
        self.api_key = api_key or os.getenv("AIAGENT_API_KEY", "")

    async def dispatch(self, request: Request, call_next):
        """中间件调度方法，处理每个进入的 HTTP 请求。

        验证流程：
        1. 跳过公开路径（健康检查、文档等）
        2. 如果未配置 API Key，允许所有请求（开发模式）
        3. 从请求头提取 API Key
        4. 使用恒定时间比较验证密钥

        Args:
            request: 进入的 HTTP 请求
            call_next: 调用下一个中间件/路由处理器的回调

        Returns:
            下一个中间件或路由处理器的响应

        Raises:
            HTTPException(401): 请求中未提供 API Key
            HTTPException(403): API Key 校验失败
        """
        # 检查当前请求路径是否在跳过列表中（健康检查、文档等无需认证）
        if request.url.path in self.SKIP_PATHS:
            return await call_next(request)  # 直接放行，不进行认证

        # 如果未配置 API Key（开发模式），允许所有请求通过
        if not self.api_key:
            return await call_next(request)

        # 优先从 X-API-Key 请求头获取密钥
        key = request.headers.get("X-API-Key", "")
        if not key:
            # 如果 X-API-Key 为空，尝试从 Authorization: Bearer <key> 中提取
            auth = request.headers.get("Authorization", "")
            if auth.startswith("Bearer "):
                key = auth[7:]  # 去掉 "Bearer " 前缀（长度为 7）获取实际密钥

        # 如果两个位置都未找到密钥，返回 401 未授权
        if not key:
            raise HTTPException(status_code=401, detail="Missing API key. Provide X-API-Key header.")

        # 使用 hmac.compare_digest 进行恒定时间比较，防止时序攻击
        # 恒定时间比较意味着无论密钥多长、匹配多少字符，比较耗时相同
        if not hmac.compare_digest(key, self.api_key):
            raise HTTPException(status_code=403, detail="Invalid API key.")

        # 验证通过，继续处理请求
        return await call_next(request)