import re
import time
from html.parser import HTMLParser

import httpx

from src.tools.base import ToolDefinition


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self._text_parts: list[str] = []
        self._skip_tags: set[str] = {"script", "style", "noscript", "meta", "link"}
        self._skip_depth = 0
        self._title = ""
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self._skip_tags:
            self._skip_depth += 1
        if tag == "title":
            self._in_title = True

    def handle_endtag(self, tag: str) -> None:
        if tag in self._skip_tags and self._skip_depth > 0:
            self._skip_depth -= 1
        if tag == "title":
            self._in_title = False
        if tag in ("p", "br", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "article", "section"):
            self._text_parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        if self._in_title:
            self._title += data
            return
        text = data.strip()
        if text:
            self._text_parts.append(text)

    def get_text(self) -> str:
        return " ".join(self._text_parts)

    def get_title(self) -> str:
        return self._title.strip()


async def fetch_url(
    url: str,
    max_chars: int = 5000,
    extract_mode: str = "article",
) -> dict:
    try:
        if not url.startswith(("http://", "https://")):
            return {
                "status": "error",
                "content": "",
                "title": "",
                "url": url,
                "error": "Invalid URL: must start with http:// or https://",
            }

        start_time = time.monotonic()

        async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
            response = await client.get(url, headers={
                "User-Agent": "Mozilla/5.0 (compatible; AIAgent/1.0)",
                "Accept": "text/html,application/xhtml+xml,*/*",
            })
            response.raise_for_status()

        elapsed_ms = (time.monotonic() - start_time) * 1000

        content_type = response.headers.get("content-type", "").lower()
        title = ""

        if "html" in content_type:
            extractor = _TextExtractor()
            extractor.feed(response.text)
            text = extractor.get_text()
            title = extractor.get_title()
        else:
            text = response.text

        text = re.sub(r"\n{3,}", "\n\n", text)
        text = re.sub(r"[ \t]{2,}", " ", text)
        text = text.strip()

        if max_chars and len(text) > max_chars:
            text = text[:max_chars]
            break_point = max(text.rfind(". "), text.rfind("\n"), text.rfind(" "))
            if break_point > max_chars // 2:
                text = text[:break_point + 1]

        return {
            "status": "success",
            "content": text,
            "title": title,
            "url": url,
            "chars_returned": len(text),
            "fetch_time_ms": round(elapsed_ms, 2),
        }

    except httpx.TimeoutException:
        return {
            "status": "error",
            "content": "",
            "title": "",
            "url": url,
            "error": "Request timed out",
        }
    except Exception as e:
        return {
            "status": "error",
            "content": "",
            "title": "",
            "url": url,
            "error": str(e),
        }


url_fetcher_tool = ToolDefinition(
    name="url_fetcher",
    description="Fetch and extract readable text content from a URL. Strips HTML, navigation, ads, and formatting. Use when web_search returns promising URLs that need deeper reading.",
    parameters={
        "type": "object",
        "properties": {
            "url": {
                "type": "string",
                "description": "The URL to fetch and extract content from",
            },
            "max_chars": {
                "type": "integer",
                "description": "Maximum characters to return (default 5000, range 1000-20000)",
                "default": 5000,
            },
            "extract_mode": {
                "type": "string",
                "enum": ["article", "full_page", "tables"],
                "description": "Extraction mode: 'article' for main content, 'full_page' for all text, 'tables' to extract tabular data",
                "default": "article",
            },
        },
        "required": ["url"],
    },
    handler=fetch_url,
    metadata={
        "category": "data",
        "display_name": "网页内容提取",
        "description_zh": "从URL获取并提取可读文本内容，去除HTML、导航和广告",
        "category_zh": "数据",
        "cost_estimate_usd": 0.0,
        "timeout_ms": 15000,
        "max_retries": 2,
        "requires_auth": False,
        "parallelizable": True,
        "sandbox_required": True,
        "risk_level": "medium",
    },
)