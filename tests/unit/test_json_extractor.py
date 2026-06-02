import pytest
from src.tools.json_extractor.json_extractor import extract_json


@pytest.mark.asyncio
async def test_extract_numbers_from_text():
    text = "Revenue was $94.8 billion. Net income was $23.6 billion. Gross margin was 46.5%."
    result = await extract_json(
        text=text,
        schema_description="Extract revenue, net_income, and gross_margin as numbers"
    )
    assert result["status"] == "success"
    assert isinstance(result["data"], dict)


@pytest.mark.asyncio
async def test_extract_simple_key_value():
    text = "Name: John Doe, Age: 30, City: New York"
    result = await extract_json(
        text=text,
        schema_description="Extract name, age, and city"
    )
    assert result["status"] == "success"
    data = result["data"]
    assert "name" in data or "Name" in data


@pytest.mark.asyncio
async def test_extract_with_output_template():
    text = "John is 30 years old from New York. He earns $50000 per year."
    result = await extract_json(
        text=text,
        schema_description="Extract person info",
        output_template={"name": None, "age": None, "city": None, "salary": None}
    )
    assert result["status"] == "success"
    data = result["data"]
    assert "name" in data
    assert "age" in data


@pytest.mark.asyncio
async def test_extract_empty_text():
    result = await extract_json(text="", schema_description="Extract name")
    assert result["status"] == "error"
    assert "error" in result


@pytest.mark.asyncio
async def test_extract_list_from_text():
    text = "Top companies: 1. Apple, 2. Microsoft, 3. Google, 4. Amazon, 5. Tesla"
    result = await extract_json(
        text=text,
        schema_description="Extract company names as a list"
    )
    assert result["status"] == "success"


@pytest.mark.asyncio
async def test_extract_dates_from_text():
    text = "The event started on 2024-01-15 and ended on 2024-06-30. The next session is 2025-03-01."
    result = await extract_json(
        text=text,
        schema_description="Extract start_date, end_date, and next_session date"
    )
    assert result["status"] == "success"


@pytest.mark.asyncio
async def test_extract_emails_from_text():
    text = "Contact john@example.com or support@company.org for more info."
    result = await extract_json(
        text=text,
        schema_description="Extract email addresses"
    )
    assert result["status"] == "success"
    data_str = str(result["data"]).lower()
    assert "john@example.com" in data_str or "support@company.org" in data_str


@pytest.mark.asyncio
async def test_extract_urls_from_text():
    text = "Visit https://example.com/page or http://test.org for details."
    result = await extract_json(
        text=text,
        schema_description="Extract URLs"
    )
    assert result["status"] == "success"


@pytest.mark.asyncio
async def test_extract_prices_from_text():
    text = "The laptop costs $1299.99, the mouse is $49.99, and the keyboard is $89.00."
    result = await extract_json(
        text=text,
        schema_description="Extract product prices"
    )
    assert result["status"] == "success"


@pytest.mark.asyncio
async def test_extract_phone_numbers():
    text = "Call us at +1-555-123-4567 or (555) 987-6543 for support."
    result = await extract_json(
        text=text,
        schema_description="Extract phone numbers"
    )
    assert result["status"] == "success"


@pytest.mark.asyncio
async def test_extract_nested_structure():
    text = "Company: TechCorp, CEO: Alice Smith. Revenue: $10M with 50 employees."
    result = await extract_json(
        text=text,
        schema_description="Extract company info with nested structure",
        output_template={"company": {"name": None, "ceo": None, "revenue": None, "employees": None}}
    )
    assert result["status"] == "success"
    data = result["data"]
    assert "company" in data


@pytest.mark.asyncio
async def test_extract_returns_confidence():
    text = "Name: Bob, Age: 25"
    result = await extract_json(text=text, schema_description="Extract name and age")
    assert result["status"] == "success"
    assert "confidence" in result
    assert 0 <= result["confidence"] <= 1.0