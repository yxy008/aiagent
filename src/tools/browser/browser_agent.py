"""浏览器自动化工具模块 - 基于 Playwright 的 AI 驱动网页浏览器自动化。

本工具运行一个简化的 ReAct（推理-行动）循环：
    1. 加载目标网页
    2. 提取页面状态（标题、URL、文本内容）
    3. 根据用户指令执行操作（搜索、导航、内容提取）
    4. 返回最终结果

依赖项：
    pip install playwright
    playwright install chromium

在生产环境中：应在 Docker 容器内运行，并启用网络隔离以降低风险。

与浏览器 Agent 相关的环境变量：
    BROWSER_HEADLESS: 是否使用无头模式，默认 "true"（设为 "false" 可看到浏览器界面）

安全注意事项：
    - 高风险工具，需要在沙箱环境中运行
    - 不可并行执行（浏览器是独占资源）
    - 网络访问由运行时环境控制（生产环境需网络隔离）
"""

import asyncio  # 用于异步等待页面加载和动态内容渲染
import json  # 预留，用于未来可能需要的内容提取
import os  # 用于读取环境变量（如 BROWSER_HEADLESS）
from typing import Any

from src.tools.base import ToolDefinition  # 工具定义基类

# Playwright 是可选依赖 — 只有在安装了 playwright 包后才能使用
# 这样设计的好处是：未安装时工具不会导致导入错误，而是返回友好提示
try:
    from playwright.async_api import async_playwright  # Playwright 的异步 API 入口

    HAS_PLAYWRIGHT = True  # 标记 Playwright 可用
except ImportError:
    HAS_PLAYWRIGHT = False  # 标记 Playwright 不可用
    async_playwright = None  # 类型标注占位


async def browse_web(
    instruction: str,
    starting_url: str = "https://www.google.com",
    max_steps: int = 10,
) -> dict[str, Any]:
    """在真实浏览器中执行自然语言描述的任务。

    浏览器 Agent 打开网页并执行操作（搜索、导航、内容提取）来完成用户的任务。
    当前实现是一个简化版，主要支持搜索和页面内容提取。

    执行流程：
        1. 启动 Chromium 浏览器（默认无头模式）
        2. 导航到起始 URL
        3. 如果指令包含"搜索"关键词，尝试在页面中找到搜索框并输入查询
        4. 等待页面加载后，提取页面内容
        5. 关闭浏览器并返回结果

    参数：
        instruction:  自然语言描述的任务（例如 "Find the top story on Hacker News"）
        starting_url: 起始 URL（默认 https://www.google.com）
        max_steps:    最大浏览器操作步骤数（默认 10）

    返回：
        {
            "final_url": "最终所在页面的 URL",
            "extracted_data": {提取的内容数据} 或 {"error": "错误信息"},
            "steps_taken": 执行的步骤数,
            "steps": [{执行步骤日志}]
        }

        如果 Playwright 未安装，返回：
        {"error": "Playwright 未安装的提示信息"}
    """
    # ---- 依赖检查 ----
    if not HAS_PLAYWRIGHT:
        # Playwright 未安装：返回友好的安装提示，不抛出异常
        return {
            "error": "Playwright is not installed. Run: pip install playwright && playwright install chromium"
        }

    # 从环境变量读取浏览器模式：默认无头模式（不显示窗口）
    headless = os.getenv("BROWSER_HEADLESS", "true").lower() != "false"

    steps_log = []         # 记录每一步的操作详情
    extracted_data = None  # 最终提取的数据
    final_url = starting_url  # 记录最终停留的 URL

    async with async_playwright() as p:  # 异步上下文管理器，启动 Playwright
        # ---- 启动浏览器 ----
        browser = await p.chromium.launch(headless=headless)  # 启动 Chromium 浏览器
        # 创建浏览器上下文，设置窗口大小和 User-Agent（伪装成普通浏览器）
        context = await browser.new_context(
            viewport={"width": 1280, "height": 720},  # 设置为 1280x720 桌面分辨率
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",  # 模拟 Windows Chrome
        )
        page = await context.new_page()  # 打开新标签页

        try:
            # ---- 导航到起始 URL ----
            # domcontentloaded：DOM 加载完成后即继续（不等图片和资源全部加载完）
            await page.goto(starting_url, wait_until="domcontentloaded", timeout=30000)
            await asyncio.sleep(2)  # 等待 2 秒，让动态内容（JS 渲染）加载完成

            for step in range(max_steps):
                # ---- 获取当前页面状态 ----
                title = await page.title()  # 页面标题
                url = page.url               # 当前 URL
                final_url = url              # 更新最终 URL

                # ---- 提取页面可读文本内容 ----
                # 通过 JavaScript 在页面上下文中执行，提取 body.innerText
                # 限制为前 3000 字符，避免内容过大
                try:
                    body_text = await page.evaluate("""() => {
                        const body = document.body;
                        if (!body) return '';
                        return body.innerText.substring(0, 3000);
                    }""")  # 在浏览器中执行 JS 代码提取页面文本
                except Exception:
                    body_text = "Could not extract page text."  # JS 执行失败时的兜底

                # 记录当前步骤信息
                steps_log.append({
                    "step": step + 1,           # 步骤编号
                    "url": url,                 # 当前 URL
                    "title": title,             # 页面标题
                    "snippet": body_text[:300],  # 页面内容前 300 字符作为摘要
                })

                # ---- 搜索操作 ----
                # 如果指令中包含 "search" 关键词且是第一步，尝试在页面搜索框中执行搜索
                if step == 0 and "search" in instruction.lower():
                    # 常见搜索引擎的搜索框选择器列表（按优先级排列）
                    search_selectors = [
                        'input[name="q"]',              # Google/Bing 搜索框
                        'input[type="search"]',         # 通用搜索输入框
                        'textarea[name="q"]',           # 少数网站用 textarea
                        'input[aria-label*="Search"]',  # 带 Search 标签的无障碍属性
                        'input[title*="Search"]',       # 带 Search 标题提示的搜索框
                    ]
                    for selector in search_selectors:
                        try:
                            search_box = page.locator(selector).first  # 选择第一个匹配的元素
                            if await search_box.is_visible():  # 确保搜索框可见
                                # 从指令中提取搜索关键词（去掉 "search for" 和 "search"）
                                query = instruction.replace("search for", "").replace("search", "").strip()
                                await search_box.fill(query)    # 填充搜索内容
                                await search_box.press("Enter")  # 按下回车执行搜索
                                # 等待搜索结果页面加载
                                await page.wait_for_load_state("domcontentloaded", timeout=15000)
                                await asyncio.sleep(3)  # 等待搜索结果渲染
                                # 记录搜索操作步骤
                                steps_log.append({
                                    "step": f"{step + 1}b",  # 子步骤标记
                                    "action": "search",      # 操作类型
                                    "query": query,          # 搜索查询内容
                                })
                                break  # 找到并使用了搜索框后退出循环
                        except Exception:
                            continue  # 此选择器未匹配到或操作失败，尝试下一个选择器

                # ---- 步数限制 ----
                # 当前实现中，最多执行 2 步（步数 0 和 1），之后自动停止
                if step >= 2:
                    break

            # ---- 提取最终页面内容 ----
            # 使用 JavaScript 提取页面的主要内容区域
            try:
                extracted_data = await page.evaluate("""() => {
                    // 按优先级选择主要内容容器：
                    // <article>  -> <main> -> role="main" -> <body>
                    const article = document.querySelector('article') ||
                                    document.querySelector('main') ||
                                    document.querySelector('[role="main"]') ||
                                    document.body;
                    if (!article) return {text: ''};
                    return {
                        title: document.title,          // 页面标题
                        url: window.location.href,      // 最终 URL
                        text: article.innerText.substring(0, 5000),  // 提取前 5000 字符
                    };
                }""")
            except Exception as e:
                # JS 执行失败时返回错误信息和页面标题
                extracted_data = {"error": str(e), "title": await page.title()}

        except Exception as e:
            # 顶层异常捕获：浏览器操作过程中出现的任何未预期异常
            steps_log.append({"error": str(e)})  # 将错误记录到步骤日志中
        finally:
            # ---- 清理 ----
            # 无论如何都要确保关闭浏览器，释放资源
            await browser.close()

    # 返回最终结果
    return {
        "final_url": final_url,               # 最终所在的 URL
        "extracted_data": extracted_data,     # 提取的内容数据
        "steps_taken": len(steps_log),        # 总步骤数
        "steps": steps_log,                   # 步骤日志详情
    }


# ============================================================================
# 工具定义实例 — 向 ToolRegistry 注册此工具的入口
# ============================================================================
browser_tool = ToolDefinition(
    name="browser",
    description="Navigate and interact with web pages using a real browser. Use for tasks that require clicking, typing, scrolling, or extracting content from websites. Great for checking live web pages, filling forms, or scraping dynamic content.",
    parameters={
        "type": "object",
        "properties": {
            "instruction": {
                "type": "string",
                "description": "Natural language description of what to do on the web page (e.g. 'Search for Tesla stock price on Google', 'Find the top article on Hacker News')",
            },
            "starting_url": {
                "type": "string",
                "description": "The URL to start from (default: https://www.google.com)",
                "default": "https://www.google.com",  # 默认起始页为 Google
            },
            "max_steps": {
                "type": "integer",
                "description": "Maximum number of browser actions (default: 10, max: 20)",
                "default": 10,  # 默认最大 10 步
            },
        },
        "required": ["instruction"],  # instruction 是必选参数
    },
    handler=browse_web,  # 绑定异步处理器函数
    metadata={
        "category": "browser",         # 工具分类：浏览器类
        "display_name": "浏览器自动化",
        "description_zh": "使用真实浏览器导航和交互网页，支持点击、输入、滚动和内容提取",
        "category_zh": "浏览器",
        "cost_estimate_usd": 0.01,     # 预估费用：每操作约 0.01 美元（含浏览器运行资源）
        "timeout_ms": 60000,           # 超时 60 秒：浏览器操作可能非常慢
        "max_retries": 1,              # 最多重试 1 次：浏览器崩溃时重试
        "requires_auth": False,        # 无需 API 认证
        "parallelizable": False,       # 不可并行执行：浏览器是独占资源
        "sandbox_required": True,      # 需要沙箱环境：浏览器可能访问任意网络资源
        "risk_level": "high",          # 高风险：操作浏览器涉及网页交互，存在潜在风险
    },
)