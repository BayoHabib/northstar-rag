"""
InMemoryEventBus — default EventBusPort implementation.

In a modular monolith, this is all you need.
Handlers are registered at startup; events are dispatched in-process.
When you extract a service, swap this with a KafkaEventBus or
RedisStreamsEventBus that implement the same EventBusPort.
The use cases never change.

Design:
- Handlers are async coroutines.
- Each event type maps to a list of handlers.
- Handler failures are caught and logged — they never crash the publisher.
- Fire-and-forget: publish() does not wait for handlers to complete
  (uses asyncio.create_task). This keeps the main response path fast.
"""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from typing import Callable, Coroutine, Any, Type

from domain.events import DomainEvent

logger = logging.getLogger(__name__)

HandlerFn = Callable[[DomainEvent], Coroutine[Any, Any, None]]


class InMemoryEventBus:
    """
    Synchronous-dispatch in-process event bus.

    Usage:
        bus = InMemoryEventBus()
        bus.subscribe(QuestionAnswered, online_eval_handler.handle)
        await bus.publish(QuestionAnswered(...))
    """

    def __init__(self, fire_and_forget: bool = True) -> None:
        self._handlers: dict[Type[DomainEvent], list[HandlerFn]] = defaultdict(list)
        self._fire_and_forget = fire_and_forget
        self._pending_tasks: set[asyncio.Task[None]] = set()

    def subscribe(self, event_type: Type[DomainEvent], handler: HandlerFn) -> None:
        self._handlers[event_type].append(handler)
        logger.debug(
            "EventBus: subscribed %s.%s to %s",
            handler.__self__.__class__.__name__ if hasattr(handler, "__self__") else "fn",
            handler.__name__ if hasattr(handler, "__name__") else repr(handler),
            event_type.__name__,
        )

    async def publish(self, event: DomainEvent) -> None:
        handlers = self._handlers.get(type(event), [])

        if not handlers:
            logger.debug("EventBus: no handlers for %s", type(event).__name__)
            return

        if self._fire_and_forget:
            # Don't await — create tasks so the publisher returns immediately.
            for handler in handlers:
                task = asyncio.create_task(self._safe_call(handler, event))
                self._pending_tasks.add(task)
                task.add_done_callback(self._pending_tasks.discard)
        else:
            # Await all handlers (useful in tests for determinism).
            await asyncio.gather(
                *[self._safe_call(h, event) for h in handlers],
                return_exceptions=True,
            )

    async def drain(self, timeout: float | None = None) -> None:
        """
        Wait for outstanding fire-and-forget handlers to complete.

        Useful at process shutdown to reduce event loss.
        If timeout is reached, pending handlers are cancelled.
        """
        if not self._pending_tasks:
            return

        tasks = tuple(self._pending_tasks)

        if timeout is None:
            await asyncio.gather(*tasks, return_exceptions=True)
            return

        done, pending = await asyncio.wait(tasks, timeout=timeout)
        if pending:
            logger.warning(
                "EventBus: cancelling %d pending handler task(s) after drain timeout %.2fs",
                len(pending),
                timeout,
            )
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)

    def pending_count(self) -> int:
        """Number of in-flight fire-and-forget handler tasks."""
        return len(self._pending_tasks)

    @staticmethod
    async def _safe_call(handler: HandlerFn, event: DomainEvent) -> None:
        try:
            await handler(event)
        except asyncio.CancelledError:
            logger.warning(
                "EventBus: handler %r cancelled for event %s",
                handler,
                type(event).__name__,
            )
            raise
        except Exception as exc:
            logger.error(
                "EventBus: handler %r failed for event %s: %s",
                handler,
                type(event).__name__,
                exc,
                exc_info=True,
            )
