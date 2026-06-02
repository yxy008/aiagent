from typing import Any

from src.tools.base import ToolDefinition


_LENGTH = {
    "m": 1.0, "meter": 1.0, "meters": 1.0,
    "km": 1000.0, "kilometer": 1000.0, "kilometers": 1000.0,
    "cm": 0.01, "centimeter": 0.01, "centimeters": 0.01,
    "mm": 0.001, "millimeter": 0.001, "millimeters": 0.001,
    "mile": 1609.344, "miles": 1609.344,
    "yard": 0.9144, "yards": 0.9144,
    "foot": 0.3048, "feet": 0.3048, "ft": 0.3048,
    "inch": 0.0254, "inches": 0.0254, "in": 0.0254,
}

_WEIGHT = {
    "g": 1.0, "gram": 1.0, "grams": 1.0,
    "kg": 1000.0, "kilogram": 1000.0, "kilograms": 1000.0,
    "mg": 0.001, "milligram": 0.001, "milligrams": 0.001,
    "ton": 1000000.0, "tons": 1000000.0,
    "lb": 453.592, "lbs": 453.592, "pound": 453.592, "pounds": 453.592,
    "oz": 28.3495, "ounce": 28.3495, "ounces": 28.3495,
}

_VOLUME = {
    "ml": 1.0, "milliliter": 1.0, "milliliters": 1.0, "millilitre": 1.0,
    "l": 1000.0, "liter": 1000.0, "liters": 1000.0, "litre": 1000.0, "litres": 1000.0,
    "gallon": 3785.41, "gallons": 3785.41, "gal": 3785.41,
    "quart": 946.353, "quarts": 946.353, "qt": 946.353,
    "pint": 473.176, "pints": 473.176, "pt": 473.176,
    "cup": 236.588, "cups": 236.588,
}

_DATA = {
    "b": 1.0, "byte": 1.0, "bytes": 1.0,
    "kb": 1000.0, "kilobyte": 1000.0, "kilobytes": 1000.0,
    "mb": 1000000.0, "megabyte": 1000000.0, "megabytes": 1000000.0,
    "gb": 1000000000.0, "gigabyte": 1000000000.0, "gigabytes": 1000000000.0,
    "tb": 1000000000000.0, "terabyte": 1000000000000.0, "terabytes": 1000000000000.0,
}

_SPEED = {
    "ms": 1.0, "m/s": 1.0, "meters_per_second": 1.0,
    "kmh": 0.277778, "km/h": 0.277778,
    "mph": 0.44704, "miles_per_hour": 0.44704,
    "knot": 0.514444, "knots": 0.514444,
}

_AREA = {
    "sqm": 1.0, "m2": 1.0, "square_meter": 1.0, "square_meters": 1.0,
    "sqkm": 1000000.0, "km2": 1000000.0, "square_kilometer": 1000000.0,
    "sqft": 0.092903, "ft2": 0.092903, "square_foot": 0.092903, "square_feet": 0.092903,
    "sqmiles": 2589988.11, "square_mile": 2589988.11, "square_miles": 2589988.11,
    "acre": 4046.86, "acres": 4046.86,
    "hectare": 10000.0, "hectares": 10000.0, "ha": 10000.0,
}

_CATEGORIES = {
    "length": _LENGTH, "weight": _WEIGHT, "volume": _VOLUME,
    "data": _DATA, "speed": _SPEED, "area": _AREA,
}


def _find_unit(unit: str) -> tuple[str, float] | None:
    unit_lower = unit.lower().strip()
    for cat_name, cat_dict in _CATEGORIES.items():
        if unit_lower in cat_dict:
            return cat_name, cat_dict[unit_lower]
    return None


def _convert_temperature(value: float, from_unit: str, to_unit: str) -> float:
    from_u = from_unit.lower().strip()
    to_u = to_unit.lower().strip()

    if from_u == to_u:
        return value

    if from_u in ("c", "celsius", "centigrade") and to_u in ("f", "fahrenheit"):
        return value * 9 / 5 + 32
    if from_u in ("f", "fahrenheit") and to_u in ("c", "celsius", "centigrade"):
        return (value - 32) * 5 / 9
    if from_u in ("c", "celsius", "centigrade") and to_u in ("k", "kelvin"):
        return value + 273.15
    if from_u in ("k", "kelvin") and to_u in ("c", "celsius", "centigrade"):
        return value - 273.15
    if from_u in ("f", "fahrenheit") and to_u in ("k", "kelvin"):
        return (value - 32) * 5 / 9 + 273.15
    if from_u in ("k", "kelvin") and to_u in ("f", "fahrenheit"):
        return (value - 273.15) * 9 / 5 + 32

    return value


async def convert_unit(
    value: float,
    from_unit: str,
    to_unit: str,
) -> dict[str, Any]:
    temp_units = {"c", "celsius", "centigrade", "f", "fahrenheit", "k", "kelvin"}
    from_lower = from_unit.lower().strip()
    to_lower = to_unit.lower().strip()

    if from_lower in temp_units and to_lower in temp_units:
        result = _convert_temperature(value, from_lower, to_lower)
        formula_map = {
            ("celsius", "fahrenheit"): "°F = °C × 9/5 + 32",
            ("fahrenheit", "celsius"): "°C = (°F - 32) × 5/9",
        }
        formula = formula_map.get((from_lower, to_lower), "temperature conversion")
        return {
            "status": "success",
            "result": round(result, 4),
            "from": f"{value} {from_unit}",
            "to": f"{round(result, 4)} {to_unit}",
            "formula": formula,
        }

    from_info = _find_unit(from_unit)
    to_info = _find_unit(to_unit)

    if from_info is None:
        return {"status": "error", "error": f"Unknown unit: '{from_unit}'"}
    if to_info is None:
        return {"status": "error", "error": f"Unknown unit: '{to_unit}'"}

    from_cat, from_base = from_info
    to_cat, to_base = to_info

    if from_cat != to_cat:
        return {"status": "error", "error": f"Cannot convert between {from_cat} and {to_cat}"}

    base_value = value * from_base
    result = base_value / to_base

    return {
        "status": "success",
        "result": round(result, 4),
        "from": f"{value} {from_unit}",
        "to": f"{round(result, 4)} {to_unit}",
        "formula": f"category: {from_cat}",
    }


unit_converter_tool = ToolDefinition(
    name="unit_converter",
    description="Convert values between different units. Supports length, weight, temperature, volume, speed, area, data storage, and currency. Use when comparing values in different units from different tools.",
    parameters={
        "type": "object",
        "properties": {
            "value": {
                "type": "number",
                "description": "The numeric value to convert",
            },
            "from_unit": {
                "type": "string",
                "description": "Source unit (e.g. 'celsius', 'km', 'USD', 'GB')",
            },
            "to_unit": {
                "type": "string",
                "description": "Target unit (e.g. 'fahrenheit', 'miles', 'CNY', 'MB')",
            },
        },
        "required": ["value", "from_unit", "to_unit"],
    },
    handler=convert_unit,
    metadata={
        "category": "compute",
        "display_name": "单位转换",
        "description_zh": "在不同单位之间转换数值，支持长度、重量、温度、体积、速度等",
        "category_zh": "计算",
        "cost_estimate_usd": 0.0,
        "timeout_ms": 3000,
        "max_retries": 0,
        "requires_auth": False,
        "parallelizable": True,
        "sandbox_required": False,
        "risk_level": "low",
    },
)