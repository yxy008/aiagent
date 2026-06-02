"""RLHF (Reinforcement Learning from Human Feedback) — feedback collection, preference dataset, scoring.

Usage:
    from src.rlhf.collector import FeedbackCollector
    from src.rlhf.preference_dataset import PreferenceDataset
    from src.rlhf.types import Rating, Feedback
    from src.rlhf.stores.memory_store import InMemoryRLHFStore
    from src.rlhf.stores.file_store import FileRLHFStore

    store = FileRLHFStore("data/rlhf_feedback.jsonl")
    await store.initialize()
    collector = FeedbackCollector(store)

    # Capture agent output
    ctx = collector.capture_context(
        session_id="abc", user_query="...", agent_response="...",
    )
    # User rates the response
    await collector.rate(ctx["message_id"], Rating.thumbs_up())

    # Export for training
    dataset = PreferenceDataset(store)
    await dataset.export_huggingface("data/prefs/")
"""

from src.rlhf.collector import FeedbackCollector
from src.rlhf.preference_dataset import PreferenceDataset
from src.rlhf.types import Rating, Feedback, PreferencePair, RatingType, FeedbackStatus
from src.rlhf.stores.memory_store import InMemoryRLHFStore
from src.rlhf.stores.file_store import FileRLHFStore

# Module-level store and collector — initialized at startup
_store: InMemoryRLHFStore | FileRLHFStore | None = None
_collector: FeedbackCollector | None = None


def init_rlhf(backend: str = "file", file_path: str = "data/rlhf_feedback.jsonl") -> FeedbackCollector:
    """Initialize the RLHF module. Call once at startup."""
    global _store, _collector

    if backend == "file":
        _store = FileRLHFStore(file_path=file_path)
    else:
        _store = InMemoryRLHFStore()

    import asyncio
    try:
        asyncio.get_event_loop()
        asyncio.create_task(_store.initialize())
    except RuntimeError:
        asyncio.run(_store.initialize())

    _collector = FeedbackCollector(_store)
    return _collector


def get_collector() -> FeedbackCollector:
    """Get the global feedback collector instance."""
    global _collector
    if _collector is None:
        _collector = init_rlhf()
    return _collector


def get_store():
    """Get the global RLHF store instance."""
    global _store
    if _store is None:
        init_rlhf()
    return _store
