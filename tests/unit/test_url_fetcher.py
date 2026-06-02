import pytest
from unittest.mock import AsyncMock, patch, MagicMock
from src.tools.url_fetcher.url_fetcher import fetch_url


@pytest.mark.asyncio
async def test_fetch_html_extracts_text():
    html = "<html><body><article><p>Hello World</p><p>More content</p></article></body></html>"
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.text = html
    mock_response.headers = {"content-type": "text/html"}

    with patch("httpx.AsyncClient.get", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = mock_response
        result = await fetch_url(url="https://example.com/article")

    assert result["status"] == "success"
    assert "Hello World" in result["content"]
    assert "More content" in result["content"]
    assert result["url"] == "https://example.com/article"


@pytest.mark.asyncio
async def test_fetch_html_default_extract_mode_article():
    html = "<html><head><title>Test</title></head><body><article><p>Article content</p></article></body></html>"
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.text = html
    mock_response.headers = {"content-type": "text/html"}

    with patch("httpx.AsyncClient.get", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = mock_response
        result = await fetch_url(url="https://example.com")

    assert result["status"] == "success"
    assert "Article content" in result["content"]


@pytest.mark.asyncio
async def test_fetch_with_max_chars_limit():
    html = "<html><body><p>" + "A" * 3000 + "</p></body></html>"
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.text = html
    mock_response.headers = {"content-type": "text/html"}

    with patch("httpx.AsyncClient.get", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = mock_response
        result = await fetch_url(url="https://example.com", max_chars=1000)

    assert result["status"] == "success"
    assert len(result["content"]) <= 1100


@pytest.mark.asyncio
async def test_fetch_non_html_returns_raw_text():
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.text = '{"key": "value"}'
    mock_response.headers = {"content-type": "application/json"}

    with patch("httpx.AsyncClient.get", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = mock_response
        result = await fetch_url(url="https://example.com/data.json")

    assert result["status"] == "success"
    assert "key" in result["content"]


@pytest.mark.asyncio
async def test_fetch_http_error_returns_error():
    mock_response = MagicMock()
    mock_response.status_code = 404
    mock_response.raise_for_status.side_effect = Exception("404 Not Found")

    with patch("httpx.AsyncClient.get", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = mock_response
        result = await fetch_url(url="https://example.com/notfound")

    assert result["status"] == "error"
    assert result["content"] == ""
    assert result["error"] != ""


@pytest.mark.asyncio
async def test_fetch_timeout_returns_error():
    import httpx

    mock_client = AsyncMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=None)
    mock_client.get = AsyncMock(side_effect=httpx.TimeoutException("timeout"))

    with patch("httpx.AsyncClient", return_value=mock_client):
        result = await fetch_url(url="https://slow.example.com")

    assert result["status"] == "error"
    assert "timeout" in result["error"].lower() or "timed out" in result["error"].lower()


@pytest.mark.asyncio
async def test_fetch_invalid_url_returns_error():
    result = await fetch_url(url="not-a-valid-url")

    assert result["status"] == "error"
    assert result["content"] == ""


@pytest.mark.asyncio
async def test_fetch_extracts_title():
    html = "<html><head><title>My Page Title</title></head><body><p>Content</p></body></html>"
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.text = html
    mock_response.headers = {"content-type": "text/html"}

    with patch("httpx.AsyncClient.get", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = mock_response
        result = await fetch_url(url="https://example.com")

    assert result["title"] == "My Page Title"


@pytest.mark.asyncio
async def test_fetch_strips_html_tags():
    html = "<html><body><p>Hello <b>World</b></p><script>alert('xss')</script></body></html>"
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.text = html
    mock_response.headers = {"content-type": "text/html"}

    with patch("httpx.AsyncClient.get", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = mock_response
        result = await fetch_url(url="https://example.com")

    assert "alert" not in result["content"]
    assert "Hello" in result["content"]
    assert "World" in result["content"]


@pytest.mark.asyncio
async def test_fetch_empty_page():
    html = "<html><body></body></html>"
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.text = html
    mock_response.headers = {"content-type": "text/html"}

    with patch("httpx.AsyncClient.get", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = mock_response
        result = await fetch_url(url="https://example.com")

    assert result["status"] == "success"


@pytest.mark.asyncio
async def test_fetch_returns_metadata():
    html = "<html><head><title>T</title></head><body><p>C</p></body></html>"
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.text = html
    mock_response.headers = {"content-type": "text/html"}

    with patch("httpx.AsyncClient.get", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = mock_response
        result = await fetch_url(url="https://example.com")

    assert "chars_returned" in result
    assert "fetch_time_ms" in result