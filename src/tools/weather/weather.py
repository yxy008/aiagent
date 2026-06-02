"""天气查询工具模块 - 封装 OpenWeatherMap API 提供天气数据。

本模块通过 OpenWeatherMap 免费 API 获取实时天气和预报数据。

数据来源：
    API 提供商：OpenWeatherMap（https://openweathermap.org/api）
    认证方式：   通过环境变量 OPENWEATHERMAP_API_KEY 提供 API 密钥
    免费额度：   每分钟 60 次调用（当前天气），适合个人和小型项目使用

支持的功能：
    - 按城市名查询（支持中文城市名）
    - 按经纬度坐标查询（格式："lat,lon"，如 "35.6762,139.6503" 表示东京）
    - 当前天气和预报数据
    - 摄氏度/华氏度切换
    - 1-5 天天气预报

API 端点：
    - 当前天气：https://api.openweathermap.org/data/2.5/weather
    - 5天预报：https://api.openweathermap.org/data/2.5/forecast
"""

import os  # 用于读取环境变量中的 API 密钥
from typing import Any

import httpx  # HTTP 客户端库，用于异步 API 调用

from src.tools.base import ToolDefinition  # 工具定义基类


async def get_weather(location: str, units: str = "metric", forecast_days: int = 1) -> dict[str, Any]:
    """获取指定地点的当前天气和天气预报。

    支持两种查询方式：
        1. 城市名称（例如 "Tokyo"、"北京"）
        2. 经纬度坐标（例如 "35.6762,139.6503" → 东京）

    API 调用流程（两个独立请求）：
        1. 调用 /weather 端点获取当前天气
        2. 调用 /forecast 端点获取未来几天的预报

    参数：
        location:      位置，可以是城市名（"Tokyo"）或 "lat,lon" 坐标（"35.6762,139.6503"）
        units:         温度单位："metric"（摄氏度，默认）或 "imperial"（华氏度）
        forecast_days: 预报天数，有效范围 1-5，默认 1 天

    返回：
        成功时：
        {
            "location": "城市名",
            "country": "国家代码",
            "current": {
                "temperature": 温度值,
                "feels_like": 体感温度,
                "humidity": 湿度百分比,
                "pressure": 气压,
                "description": "天气描述（如 'clear sky'）",
                "wind_speed": 风速,
                "wind_direction": 风向（度）,
                "visibility": 能见度（米）,
                "units": "celsius" 或 "fahrenheit"
            },
            "forecast": [
                {"time": "时间", "temperature": 温度, "description": "描述", ...},
                ...
            ],
            "units": "metric" 或 "imperial"
        }

        失败时：
        {"error": "错误信息"}
    """
    # 从环境变量读取 API 密钥
    api_key = os.getenv("OPENWEATHERMAP_API_KEY", "")
    if not api_key:
        # API 密钥未配置：返回友好错误信息，不抛出异常
        return {"error": "OPENWEATHERMAP_API_KEY not configured. Set it in .env or environment."}

    async with httpx.AsyncClient() as client:  # 创建异步 HTTP 客户端
        # ---- 构建请求参数 ----
        params: dict[str, Any] = {
            "appid": api_key,   # API 认证密钥
            "units": units,     # 温度单位
            # 预报数据点数量：每天返回 8 个数据点（每 3 小时一个），forecast_days 限制在 [1,5] 内
            "cnt": min(max(forecast_days, 1), 5) * 8,
        }

        # ---- 根据 location 格式决定查询方式 ----
        # 判断是否为经纬度坐标格式："lat,lon"
        # 检查方法：逗号两侧的部分去掉小数点和负号后都是纯数字
        if "," in location and all(
            p.strip().replace(".", "").replace("-", "").isdigit() for p in location.split(",")
        ):
            # 经纬度坐标模式：拆分为 lat 和 lon
            lat, lon = location.split(",", 1)  # 以第一个逗号分割
            params["lat"] = lat.strip()
            params["lon"] = lon.strip()
        else:
            # 城市名称模式
            params["q"] = location

        # ---- 请求当前天气 ----
        # 使用 /weather 端点，移除 "cnt" 参数（当前天气不需要此参数）
        current_resp = await client.get(
            "https://api.openweathermap.org/data/2.5/weather",
            params={k: v for k, v in params.items() if k != "cnt"},  # 过滤掉 cnt 参数
            timeout=10.0,  # HTTP 超时 10 秒
        )
        if current_resp.status_code == 404:
            # 404 错误分支：地点未找到（如输入了不存在的城市名）
            return {"error": f"Location '{location}' not found."}
        current_resp.raise_for_status()  # 其他非 200 状态码抛出异常
        current_data = current_resp.json()  # 解析当前天气 JSON 响应

        # ---- 请求天气预报 ----
        forecast_resp = await client.get(
            "https://api.openweathermap.org/data/2.5/forecast",
            params=params,    # 预报需要 cnt 参数
            timeout=10.0,     # HTTP 超时 10 秒
        )
        forecast_resp.raise_for_status()  # 非 200 状态码抛出异常
        forecast_data = forecast_resp.json()  # 解析预报 JSON 响应

        # ---- 格式化当前天气数据 ----
        current = {
            "temperature": current_data["main"]["temp"],                # 当前温度
            "feels_like": current_data["main"]["feels_like"],           # 体感温度
            "humidity": current_data["main"]["humidity"],               # 湿度（%）
            "pressure": current_data["main"]["pressure"],               # 气压（hPa）
            "description": current_data["weather"][0]["description"],   # 天气描述
            "wind_speed": current_data["wind"]["speed"],                # 风速
            "wind_direction": current_data["wind"].get("deg", 0),       # 风向（度数，0-360）
            "visibility": current_data.get("visibility", 0),            # 能见度（米）
            "units": "celsius" if units == "metric" else "fahrenheit",  # 温度单位标签
        }

        # ---- 格式化天气预报数据 ----
        forecast = []
        for entry in forecast_data.get("list", []):  # API 返回的预报列表（每 3 小时一个数据点）
            forecast.append({
                "time": entry["dt_txt"],                              # 预报时间（如 "2024-01-15 12:00:00"）
                "temperature": entry["main"]["temp"],                 # 预报温度
                "description": entry["weather"][0]["description"],    # 天气描述
                "humidity": entry["main"]["humidity"],                # 湿度
                "wind_speed": entry["wind"]["speed"],                 # 风速
            })

        return {
            "location": current_data["name"],                        # 地点名称（API 返回的标准化名称）
            "country": current_data.get("sys", {}).get("country", ""),  # 国家代码（如 "JP"、"CN"）
            "current": current,                                      # 当前天气
            "forecast": forecast[: forecast_days * 8],               # 预报数据（截取到请求的天数）
            "units": "metric" if units == "metric" else "imperial",  # 温度单位
        }


# ============================================================================
# 工具定义实例 — 向 ToolRegistry 注册此工具的入口
# ============================================================================
weather_tool = ToolDefinition(
    name="weather",
    description="Get current weather and forecast for any city or location. Returns temperature, humidity, wind, and conditions.",
    parameters={
        "type": "object",
        "properties": {
            "location": {
                "type": "string",
                "description": "City name (e.g. 'Tokyo') or geographic coordinates (e.g. '35.6762,139.6503')",
            },
            "units": {
                "type": "string",
                "enum": ["metric", "imperial"],       # 限定可选值
                "description": "Temperature units: 'metric' for Celsius, 'imperial' for Fahrenheit",
                "default": "metric",                  # 默认摄氏度
            },
            "forecast_days": {
                "type": "integer",
                "description": "Number of forecast days (1-5, default 1)",
                "default": 1,                         # 默认 1 天预报
            },
        },
        "required": ["location"],  # location 是必选参数
    },
    handler=get_weather,  # 绑定异步处理器函数
    metadata={
        "category": "data",            # 工具分类：数据类
        "display_name": "天气查询",
        "description_zh": "查询任意城市或地点的当前天气和预报，返回温度、湿度、风速和天气状况",
        "category_zh": "数据",
        "cost_estimate_usd": 0.0,      # 免费 API 额度
        "timeout_ms": 10000,           # 超时 10 秒：需要两次 API 调用
        "max_retries": 2,              # 最多重试 2 次
        "requires_auth": True,         # 需要 API 密钥认证
        "parallelizable": True,        # 可并行查询不同地点
        "sandbox_required": False,     # 无需沙箱
        "risk_level": "low",           # 低风险：只读操作
    },
)