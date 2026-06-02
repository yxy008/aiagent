"""全局异常处理器 —— 将各类异常映射为统一的 JSON 错误响应。

注册三类异常处理器：
1. HTTPException：FastAPI/Starlette 的标准 HTTP 异常
2. RequestValidationError：请求参数校验失败异常
3. Exception：所有未预期的运行时异常（兜底处理）
"""

# FastAPI: 应用实例，用于注册异常处理器
# Request: 请求对象
from fastapi import FastAPI, Request
# JSONResponse: JSON 格式的 HTTP 响应
from fastapi.responses import JSONResponse
# RequestValidationError: 请求体验证失败时抛出的异常
from fastapi.exceptions import RequestValidationError
# HTTPException: Starlette 的标准 HTTP 异常
from starlette.exceptions import HTTPException

# structlog: 结构化日志库
import structlog

# 创建模块级别的结构化日志记录器
logger = structlog.get_logger(__name__)


def register_error_handlers(app: FastAPI) -> None:
    """在 FastAPI 应用上注册全局异常处理器。

    注册后，当任何路由处理器中抛出异常时，FastAPI 会自动调用
    对应的异常处理器，返回统一的 JSON 错误响应格式。

    Args:
        app: FastAPI 应用实例
    """

    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException):
        """处理 HTTPException 异常（如 404, 401, 403 等标准 HTTP 错误）。

        这些异常通常由中间件（如认证中间件）或路由处理器主动抛出。

        Args:
            request: 触发异常的请求对象
            exc: HTTP 异常实例，包含状态码和详情

        Returns:
            统一格式的 JSON 错误响应
        """
        return JSONResponse(
            status_code=exc.status_code,  # 保留原始 HTTP 状态码
            content={
                "error": exc.detail,  # 错误描述（来自异常的 detail 属性）
                "code": f"HTTP_{exc.status_code}",  # 错误码，格式为 HTTP_<状态码>
                "detail": None,  # 无额外详情（HTTPException 的 detail 已包含在 error 中）
            },
            headers=getattr(exc, "headers", {}),  # 保留异常中的自定义响应头（如 Retry-After）
        )

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request: Request, exc: RequestValidationError):
        """处理请求参数校验失败异常。

        当 Pydantic 模型校验失败时（如缺少必填字段、类型不匹配等），
        FastAPI 会自动抛出此异常。

        Args:
            request: 触发异常的请求对象
            exc: 校验异常实例，包含具体的校验错误列表

        Returns:
            422 状态码的 JSON 错误响应，附带详细校验错误信息
        """
        # 记录校验失败警告到日志，便于排查客户端传入的异常数据
        logger.warning("validation_error", errors=exc.errors(), path=request.url.path)
        return JSONResponse(
            status_code=422,  # Unprocessable Entity
            content={
                "error": "Validation error",  # 统一的校验错误描述
                "detail": exc.errors(),  # Pydantic 的校验错误详情列表
                "code": "VALIDATION_ERROR",  # 错误码
            },
        )

    @app.exception_handler(Exception)
    async def general_exception_handler(request: Request, exc: Exception):
        """处理所有未预期的异常（兜底处理器）。

        当发生未捕获的运行时异常时（如数据库连接失败、内存不足等），
        此处理器确保返回 500 错误而非 FastAPI 默认的 HTML 错误页面。

        Args:
            request: 触发异常的请求对象
            exc: 异常实例

        Returns:
            500 状态码的 JSON 错误响应。在调试模式下返回异常详情，
            生产模式下隐藏详情以防止敏感信息泄露。
        """
        # 记录完整异常信息到日志，包含堆栈追踪
        logger.error("unhandled_error", error=str(exc), path=request.url.path, exc_info=True)
        return JSONResponse(
            status_code=500,  # Internal Server Error
            content={
                "error": "Internal server error",  # 统一的内部错误描述
                # 仅在调试模式（app.debug=True）下返回异常详情，避免生产环境信息泄露
                "detail": str(exc) if app.debug else None,
                "code": "INTERNAL_ERROR",  # 错误码
            },
        )