"""AgentScope eval platform integration — protocol adapter + trace reporting.

Usage:
    from src.eval.adapter import EvalAdapter
    from src.eval.trace_reporter import TraceReporter, init_trace_reporter

    # Adapter: translate aiagent ↔ AgentScope protocols
    result = await EvalAdapter.from_chat_response(chat_result)

    # Trace reporter: embed AgentScope SDK for observability
    reporter = init_trace_reporter(endpoint="...", api_key="agev_...")
"""

from src.eval.adapter import EvalAdapter
from src.eval.trace_reporter import TraceReporter, init_trace_reporter

__all__ = ["EvalAdapter", "TraceReporter", "init_trace_reporter"]
