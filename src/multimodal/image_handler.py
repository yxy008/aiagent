"""multimodal.image_handler - 图片处理器。

提供图片加载、验证和预处理功能，用于多模态输入。
支持：
- 本地文件（自动转换为 base64 data URL）
- HTTP(S) URL（直接传递 —— OpenAI 自行获取）
- Base64 data URL（验证后直接使用）
- 常见格式：PNG、JPEG、GIF、WebP

安全限制：
- 文件大小上限：20 MB
- Base64 解码后大小上限：10 MB
"""

from __future__ import annotations

import base64
import io
import mimetypes
from pathlib import Path

import structlog

from src.multimodal.types import ImageContent, ImageDetail

logger = structlog.get_logger(__name__)

# 支持的图片格式 —— 与 OpenAI Vision API 兼容
SUPPORTED_FORMATS = {"image/png", "image/jpeg", "image/gif", "image/webp"}
MAX_FILE_SIZE_BYTES = 20 * 1024 * 1024  # 20 MB —— 文件大小上限
MAX_BASE64_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB —— base64 解码后上限（编码约 13.7 MB）


def is_supported_format(mime_type: str) -> bool:
    """检查 MIME 类型是否为支持的图片格式。

    Args:
        mime_type: MIME 类型字符串。

    Returns:
        是支持的格式返回 True。
    """
    return mime_type in SUPPORTED_FORMATS


def validate_image_url(url: str) -> bool:
    """验证图片 URL 是否格式有效。

    接受：
    - http:// 或 https:// 开头的 URL
    - data:image/ 开头的 base64 data URL（含支持的格式子串）

    Args:
        url: 待验证的 URL 字符串。

    Returns:
        格式有效返回 True。
    """
    if url.startswith("http://") or url.startswith("https://"):
        return True  # HTTP(S) URL 总是认可
    if url.startswith("data:image/"):
        # data URL 检查格式子串是否包含支持的格式
        parts = url.split(",", 1)
        if len(parts) == 2:
            header = parts[0]
            return any(fmt in header for fmt in ["png", "jpeg", "jpg", "gif", "webp"])
    return False


def validate_image_file(file_path: str) -> dict[str, Any]:
    """验证本地图片文件并返回元数据。

    检查项：
    1. 文件是否存在
    2. 是否为普通文件
    3. 文件大小是否在限制内
    4. 格式是否支持

    Args:
        file_path: 文件路径。

    Returns:
        {"valid": True, "mime_type": ..., "size_bytes": ..., "path": ...}
        或 {"valid": False, "error": "错误信息"}。
    """
    path = Path(file_path)
    if not path.exists():
        return {"valid": False, "error": f"File not found: {file_path}"}

    if not path.is_file():
        return {"valid": False, "error": f"Not a file: {file_path}"}

    size = path.stat().st_size  # 获取文件大小
    if size > MAX_FILE_SIZE_BYTES:
        return {"valid": False, "error": f"File too large: {size} bytes (max {MAX_FILE_SIZE_BYTES})"}

    # 根据扩展名猜测 MIME 类型
    mime_type = mimetypes.guess_type(file_path)[0] or "application/octet-stream"
    if not is_supported_format(mime_type):
        return {"valid": False, "error": f"Unsupported format: {mime_type}"}

    return {"valid": True, "mime_type": mime_type, "size_bytes": size, "path": str(path)}


async def load_image(file_path: str, detail: ImageDetail = ImageDetail.AUTO) -> ImageContent:
    """加载本地图片文件为 ImageContent。

    先验证文件（格式、大小），再自动转换为 base64 data URL。

    Args:
        file_path: 本地图片文件路径。
        detail: Vision API 的分辨率细节。

    Returns:
        ImageContent 实例。

    Raises:
        FileNotFoundError: 文件不存在。
        ValueError: 格式不支持或文件过大。
    """
    result = validate_image_file(file_path)
    if not result["valid"]:
        raise ValueError(result["error"])

    return ImageContent.from_file(file_path, detail)


async def load_image_bytes(data: bytes, mime_type: str = "image/png", detail: ImageDetail = ImageDetail.AUTO) -> ImageContent:
    """从内存中的图片字节创建 ImageContent。

    Args:
        data: 图片原始字节。
        mime_type: MIME 类型。
        detail: 分辨率细节。

    Returns:
        ImageContent 实例。

    Raises:
        ValueError: 格式不支持或数据过大。
    """
    if not is_supported_format(mime_type):
        raise ValueError(f"Unsupported image format: {mime_type}")

    if len(data) > MAX_FILE_SIZE_BYTES:
        raise ValueError(f"Image too large: {len(data)} bytes (max {MAX_FILE_SIZE_BYTES})")

    return ImageContent.from_bytes(data, mime_type, detail)


def get_image_dimensions(data: bytes) -> tuple[int, int] | None:
    """从图片头部字节获取宽高尺寸。

    尝试使用 PIL (Pillow) 读取尺寸，如果未安装则返回 None。

    Args:
        data: 图片原始字节。

    Returns:
        (width, height) 元组，或 None（PIL 不可用时）。
    """
    try:
        from PIL import Image
        img = Image.open(io.BytesIO(data))  # 从内存打开图片
        return img.size  # 返回 (width, height)
    except ImportError:
        pass  # PIL 未安装
    except Exception:
        pass  # 图片损坏或格式问题
    return None