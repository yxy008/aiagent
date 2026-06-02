"""RLHF tests — feedback collector, preference dataset, and storage."""

import json
import tempfile
from pathlib import Path

import pytest

from src.rlhf.types import (
    Rating,
    Feedback,
    PreferencePair,
    RatingType,
    FeedbackStatus,
)
from src.rlhf.collector import FeedbackCollector
from src.rlhf.preference_dataset import PreferenceDataset
from src.rlhf.stores.memory_store import InMemoryRLHFStore
from src.rlhf.stores.file_store import FileRLHFStore


# ═══════════════════════════════════════════════════════════════
# Types
# ═══════════════════════════════════════════════════════════════

class TestRating:
    def test_thumbs_up(self):
        r = Rating.thumbs_up()
        assert r.rating_type == RatingType.THUMBS
        assert r.score == 1.0

    def test_thumbs_down(self):
        r = Rating.thumbs_down()
        assert r.rating_type == RatingType.THUMBS
        assert r.score == 0.0

    def test_stars(self):
        r = Rating.stars(4, comment="Pretty good")
        assert r.rating_type == RatingType.STARS
        assert r.score == 4.0
        assert r.comment == "Pretty good"

    def test_stars_clamped_high(self):
        r = Rating.stars(10)  # clamped to 5
        assert r.score == 5.0

    def test_stars_clamped_low(self):
        r = Rating.stars(0)  # clamped to 1
        assert r.score == 1.0

    def test_pairwise(self):
        r = Rating.pairwise(preferred_index=1)
        assert r.rating_type == RatingType.PAIRWISE
        assert r.preferred_index == 1

    def test_to_dict(self):
        r = Rating.thumbs_up()
        d = r.to_dict()
        assert d["rating_type"] == "thumbs"
        assert d["score"] == 1.0

    def test_from_dict(self):
        r = Rating.from_dict({"rating_type": "stars", "score": 4.5, "comment": "nice"})
        assert r.rating_type == RatingType.STARS
        assert r.score == 4.5
        assert r.comment == "nice"


class TestFeedback:
    def test_create_feedback(self):
        f = Feedback(
            session_id="s1",
            message_id="m1",
            user_query="What is AI?",
            agent_response="AI is artificial intelligence.",
            rating=Rating.thumbs_up(),
            model="gpt-4",
        )
        assert f.id
        assert f.status == FeedbackStatus.PENDING
        assert f.rating.rating_type == RatingType.THUMBS

    def test_to_dict(self):
        f = Feedback(
            session_id="s1",
            message_id="m1",
            user_query="Hello",
            agent_response="Hi!",
            rating=Rating.stars(5),
        )
        d = f.to_dict()
        assert d["session_id"] == "s1"
        assert d["rating"]["rating_type"] == "stars"

    def test_from_dict(self):
        data = {
            "id": "abc123",
            "session_id": "s1",
            "message_id": "m1",
            "user_query": "Q",
            "agent_response": "A",
            "rating": {"rating_type": "thumbs", "score": 1.0},
        }
        f = Feedback.from_dict(data)
        assert f.id == "abc123"
        assert f.rating.rating_type == RatingType.THUMBS


class TestPreferencePair:
    def test_create(self):
        pair = PreferencePair(
            prompt="What is Python?",
            chosen="Python is a programming language.",
            rejected="Python is a snake.",
            chosen_score=1.0,
            rejected_score=0.0,
        )
        assert pair.chosen_score > pair.rejected_score

    def test_to_dict(self):
        pair = PreferencePair(
            prompt="Q?",
            chosen="Good answer",
            rejected="Bad answer",
            chosen_score=1.0,
            rejected_score=0.0,
        )
        d = pair.to_dict()
        assert d["prompt"] == "Q?"
        assert d["chosen"] == "Good answer"
        assert d["rejected"] == "Bad answer"


# ═══════════════════════════════════════════════════════════════
# FeedbackCollector
# ═══════════════════════════════════════════════════════════════

@pytest.fixture
def store():
    return InMemoryRLHFStore()


@pytest.fixture
def collector(store):
    return FeedbackCollector(store)


class TestFeedbackCollector:
    @pytest.mark.asyncio
    async def test_capture_and_rate(self, collector):
        ctx = collector.capture_context(
            session_id="s1",
            user_query="What is 2+2?",
            agent_response="The answer is 4.",
            agent_iterations=2,
            tool_calls=[{"tool": "calculator", "arguments": {"expression": "2+2"}}],
            tokens_used=15,
            latency_ms=500.0,
            model="gpt-4",
        )
        assert "message_id" in ctx

        feedback = await collector.rate(message_id=ctx["message_id"], rating=Rating.thumbs_up())
        assert feedback is not None
        assert feedback.message_id == ctx["message_id"]
        assert feedback.rating.score == 1.0

    @pytest.mark.asyncio
    async def test_rate_unknown_message(self, collector):
        fb = await collector.rate(message_id="nonexistent", rating=Rating.thumbs_up())
        assert fb is None

    @pytest.mark.asyncio
    async def test_submit_feedback(self, collector):
        fb = await collector.submit_feedback(
            session_id="s1",
            user_query="Q",
            agent_response="A",
            rating=Rating.stars(4),
        )
        assert fb is not None
        assert fb.status == FeedbackStatus.PENDING
        assert fb.user_query == "Q"

    @pytest.mark.asyncio
    async def test_compare_pairwise(self, collector):
        fb_a, fb_b = await collector.compare_pairwise(
            session_id="s1",
            user_query="Q",
            response_a="Response A",
            response_b="Response B",
            preferred_index=0,
        )
        assert fb_a.rating.score == 5.0  # preferred A
        assert fb_b.rating.score == 1.0

    @pytest.mark.asyncio
    async def test_get_feedback(self, collector):
        fb = await collector.submit_feedback(
            session_id="s1",
            user_query="Q",
            agent_response="A",
            rating=Rating.thumbs_up(),
        )
        retrieved = await collector.get_feedback(fb.id)
        assert retrieved is not None
        assert retrieved.id == fb.id

    @pytest.mark.asyncio
    async def test_get_stats(self, collector):
        await collector.submit_feedback(
            session_id="s1",
            user_query="Q",
            agent_response="A",
            rating=Rating.thumbs_up(),
        )
        stats = await collector.get_stats()
        assert stats["total_feedback"] == 1
        assert stats["average_score"] == 1.0

    @pytest.mark.asyncio
    async def test_query_feedback(self, collector):
        await collector.submit_feedback(session_id="abc", user_query="Q1", agent_response="A1", rating=Rating.stars(3))
        await collector.submit_feedback(session_id="abc", user_query="Q2", agent_response="A2", rating=Rating.stars(5))
        await collector.submit_feedback(session_id="xyz", user_query="Q3", agent_response="A3", rating=Rating.stars(4))
        results = await collector.query_feedback(session_id="abc")
        assert len(results) == 2


# ═══════════════════════════════════════════════════════════════
# InMemoryRLHFStore
# ═══════════════════════════════════════════════════════════════

class TestInMemoryRLHFStore:
    @pytest.fixture
    async def store(self):
        s = InMemoryRLHFStore()
        await s.initialize()
        return s

    @pytest.fixture
    async def populated_store(self, store):
        for i in range(5):
            fb = Feedback(
                session_id="s",
                message_id=f"m{i}",
                user_query="What is Python?",
                agent_response=f"Answer version {i}",
                rating=Rating.stars(float(i + 1)),
            )
            await store.save(fb)
        return store

    @pytest.mark.asyncio
    async def test_initialize(self, store):
        stats = await store.stats()
        assert stats["total_feedback"] == 0

    @pytest.mark.asyncio
    async def test_save_and_get(self, store):
        fb = Feedback(
            session_id="s1",
            message_id="m1",
            user_query="Q",
            agent_response="A",
            rating=Rating.thumbs_up(),
        )
        await store.save(fb)
        retrieved = await store.get(fb.id)
        assert retrieved is not None
        assert retrieved.user_query == "Q"

    @pytest.mark.asyncio
    async def test_query_by_session(self, populated_store):
        results = await populated_store.query(session_id="s")
        assert len(results) == 5

    @pytest.mark.asyncio
    async def test_query_by_status(self, populated_store):
        results = await populated_store.query(status="pending")
        assert len(results) == 5

    @pytest.mark.asyncio
    async def test_build_preference_pairs(self, populated_store):
        pairs = await populated_store.build_preference_pairs(min_score_delta=1.0)
        # Scores: 1.0, 2.0, 3.0, 4.0, 5.0 — delta = 4.0 >= 1.0
        assert len(pairs) >= 1
        assert pairs[0].chosen_score > pairs[0].rejected_score

    @pytest.mark.asyncio
    async def test_build_preference_pairs_no_delta(self):
        store = InMemoryRLHFStore()
        for score in [3.0, 3.0, 3.0]:
            fb = Feedback(
                session_id="s",
                message_id=f"m{score}",
                user_query="Same Q",
                agent_response="Same A",
                rating=Rating.stars(score),
            )
            await store.save(fb)
        pairs = await store.build_preference_pairs(min_score_delta=2.0)
        assert len(pairs) == 0

    @pytest.mark.asyncio
    async def test_stats(self, populated_store):
        stats = await populated_store.stats()
        assert stats["total_feedback"] == 5
        assert 1.0 <= stats["average_score"] <= 5.0
        assert "score_distribution" in stats
        assert "thumbs_up" in stats


# ═══════════════════════════════════════════════════════════════
# FileRLHFStore
# ═══════════════════════════════════════════════════════════════

class TestFileRLHFStore:
    @pytest.mark.asyncio
    async def test_save_and_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "feedback.jsonl"
            store = FileRLHFStore(file_path=str(path))
            await store.initialize()

            fb = Feedback(
                session_id="s1",
                message_id="m1",
                user_query="Q?",
                agent_response="A!",
                rating=Rating.thumbs_up(),
            )
            await store.save(fb)

            # Load in a new store instance
            store2 = FileRLHFStore(file_path=str(path))
            await store2.initialize()
            retrieved = await store2.get(fb.id)
            assert retrieved is not None
            assert retrieved.user_query == "Q?"
            assert retrieved.rating.score == 1.0

    @pytest.mark.asyncio
    async def test_persistence_across_instances(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "feedback.jsonl"
            store1 = FileRLHFStore(file_path=str(path))
            await store1.initialize()
            fb = Feedback(
                session_id="s",
                message_id="m",
                user_query="Test Q",
                agent_response="Test A",
                rating=Rating.stars(4),
            )
            await store1.save(fb)

            store2 = FileRLHFStore(file_path=str(path))
            await store2.initialize()
            stats = await store2.stats()
            assert stats["total_feedback"] == 1


# ═══════════════════════════════════════════════════════════════
# PreferenceDataset
# ═══════════════════════════════════════════════════════════════

class TestPreferenceDataset:
    @pytest.fixture
    async def store_with_pairs(self):
        store = InMemoryRLHFStore()
        # Create pairs with same prompt, different scores
        for query_base in ["Question A", "Question B"]:
            fb_good = Feedback(
                session_id="s",
                message_id=f"m-{query_base}-good",
                user_query=query_base,
                agent_response=f"Good answer for {query_base}",
                rating=Rating.stars(5),
            )
            fb_bad = Feedback(
                session_id="s",
                message_id=f"m-{query_base}-bad",
                user_query=query_base,
                agent_response=f"Bad answer for {query_base}",
                rating=Rating.stars(1),
            )
            await store.save(fb_good)
            await store.save(fb_bad)
        return store

    @pytest.fixture
    def dataset(self, store_with_pairs):
        return PreferenceDataset(store_with_pairs)

    @pytest.mark.asyncio
    async def test_build_pairs(self, dataset):
        pairs = await dataset.build_pairs(min_score_delta=1.0)
        assert len(pairs) >= 1
        for pair in pairs:
            assert pair.chosen_score > pair.rejected_score

    @pytest.mark.asyncio
    async def test_export_huggingface(self, dataset):
        with tempfile.TemporaryDirectory() as tmp:
            result = await dataset.export_huggingface(
                output_path=f"{tmp}/hf",
                min_score_delta=1.0,
            )
            assert "train" in result
            assert Path(result["train"]).exists()
            # Verify file content
            with open(result["train"], encoding="utf-8") as f:
                lines = f.readlines()
                assert len(lines) >= 1
                record = json.loads(lines[0])
                assert "prompt" in record
                assert "chosen" in record
                assert "rejected" in record

    @pytest.mark.asyncio
    async def test_export_openai(self, dataset):
        with tempfile.TemporaryDirectory() as tmp:
            path = await dataset.export_openai(
                output_path=f"{tmp}/openai.jsonl",
                min_score_delta=1.0,
            )
            assert Path(path).exists()
            with open(path, encoding="utf-8") as f:
                lines = f.readlines()
                assert len(lines) >= 1
                record = json.loads(lines[0])
                assert "messages" in record
                assert record["messages"][0]["role"] == "user"

    @pytest.mark.asyncio
    async def test_export_jsonl(self, dataset):
        with tempfile.TemporaryDirectory() as tmp:
            path = await dataset.export_jsonl(
                output_path=f"{tmp}/pairs.jsonl",
                min_score_delta=1.0,
            )
            assert Path(path).exists()

    @pytest.mark.asyncio
    async def test_export_all(self, dataset):
        with tempfile.TemporaryDirectory() as tmp:
            result = await dataset.export_all(output_dir=tmp, min_score_delta=1.0)
            assert "huggingface" in result
            assert "openai" in result
            assert "jsonl" in result

    @pytest.mark.asyncio
    async def test_empty_dataset(self):
        store = InMemoryRLHFStore()
        ds = PreferenceDataset(store)
        pairs = await ds.build_pairs()
        assert pairs == []
