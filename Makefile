.PHONY: install dev-install run test lint format clean

install:
	pip install -e .

dev-install:
	pip install -e ".[dev,all]"

run:
	python -m src.agent.cli

serve:
	uvicorn src.api.app:create_app --factory --host 0.0.0.0 --port 8000 --reload

test:
	pytest tests/ -v

test-cov:
	pytest tests/ -v --cov=src --cov-report=html

lint:
	ruff check src/ tests/

format:
	ruff format src/ tests/

typecheck:
	mypy src/

clean:
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete
	rm -rf .pytest_cache .mypy_cache .ruff_cache htmlcov .coverage
