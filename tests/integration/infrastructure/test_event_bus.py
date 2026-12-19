"""
Integration tests for InMemoryEventBus.

Task 1 fix: all QuestionAnswered constructions use the current contract
(trace_id + query_text only — no answer_text, source_ids, session_id).
"""

from __future__ import annotations

import asyncio
import pytest
from unittest.mock import AsyncMock

from infrastructure.persistence.in_memory_event_bus import InMemoryEventBus
from domain.events import QuestionAnswered, DocumentIngested, DomainEvent


class TestInMemoryEventBus:
    @pytest.mark.asyncio
    async def test_registered_handler_is_called(self):
        bus = InMemoryEventBus(fire_and_forget=False)
        handler = AsyncMock()
        bus.subscribe(QuestionAnswered, handler)

        event = QuestionAnswered(trace_id="t1", query_text="Test?")
        await bus.publish(event)

        handler.assert_called_once_with(event)

    @pytest.mark.asyncio
    async def test_handler_receives_correct_event_type(self):
        bus = InMemoryEventBus(fire_and_forget=False)
        received: list[DomainEvent] = []

        async def capture(event):
            received.append(event)

        bus.subscribe(QuestionAnswered, capture)

        qa_event = QuestionAnswered(trace_id="t1", query_text="Q?")
        doc_event = DocumentIngested(document_id="d1", source_uri="file://doc.pdf", chunk_count=5)

        await bus.publish(qa_event)
        await bus.publish(doc_event)

        # Only the QuestionAnswered handler should have fired.
        assert len(received) == 1
        assert received[0] is qa_event

    @pytest.mark.asyncio
    async def test_multiple_handlers_on_same_event(self):
        bus = InMemoryEventBus(fire_and_forget=False)
        h1 = AsyncMock()
        h2 = AsyncMock()

        bus.subscribe(QuestionAnswered, h1)
        bus.subscribe(QuestionAnswered, h2)

        event = QuestionAnswered(trace_id="t1", query_text="Q?")
        await bus.publish(event)

        h1.assert_called_once()
        h2.assert_called_once()

    @pytest.mark.asyncio
    async def test_failing_handler_does_not_crash_bus(self):
        bus = InMemoryEventBus(fire_and_forget=False)

        async def bad_handler(event):
            raise RuntimeError("Handler exploded!")

        good_handler = AsyncMock()

        bus.subscribe(QuestionAnswered, bad_handler)
        bus.subscribe(QuestionAnswered, good_handler)

        event = QuestionAnswered(trace_id="t1", query_text="Q?")

        # Must not raise.
        await bus.publish(event)

        # Good handler must still have been called.
        good_handler.assert_called_once()

    @pytest.mark.asyncio
    async def test_no_handlers_is_silent(self):
        bus = InMemoryEventBus(fire_and_forget=False)
        event = QuestionAnswered(trace_id="t1", query_text="Q?")
        # Must not raise.
        await bus.publish(event)

    @pytest.mark.asyncio
    async def test_fire_and_forget_mode_returns_immediately(self):
        bus = InMemoryEventBus(fire_and_forget=True)
        completed: list[bool] = []

        async def slow_handler(event):
            await asyncio.sleep(0.05)
            completed.append(True)

        bus.subscribe(QuestionAnswered, slow_handler)

        event = QuestionAnswered(trace_id="t1", query_text="Q?")
        await bus.publish(event)

        # Task created but not yet finished.
        assert len(completed) == 0

        # Give it time to complete.
        await asyncio.sleep(0.1)
        assert len(completed) == 1

    @pytest.mark.asyncio
    async def test_event_fields_match_current_contract(self):
        """
        Regression guard: QuestionAnswered must only carry trace_id + query_text.
        If this test fails, the event contract has grown unexpectedly.
        """
        event = QuestionAnswered(trace_id="t1", query_text="Q?")

        assert event.trace_id == "t1"
        assert event.query_text == "Q?"

        # These fields must NOT exist on the event.
        assert not hasattr(event, "answer_text")
        assert not hasattr(event, "source_ids")
        assert not hasattr(event, "model_identifier")
        assert not hasattr(event, "session_id")
