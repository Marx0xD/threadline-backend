import asyncio
import json
import logging
from contextlib import suppress
from typing import Any
from uuid import UUID

from redis.asyncio import Redis

from app.core.config import get_settings
from app.features.realtime import REALTIME_CHANNEL
from app.features.realtime.manager import (
    RealtimeConnectionManager,
    connection_manager,
)

logger = logging.getLogger(__name__)


class RealtimeSubscriber:
    def __init__(
        self,
        *,
        manager: RealtimeConnectionManager = connection_manager,
        redis_url: str | None = None,
        channel: str = REALTIME_CHANNEL,
    ) -> None:
        self._manager = manager
        self._redis_url = redis_url or get_settings().redis_url
        self._channel = channel
        self._task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        if self._task is not None and not self._task.done():
            return

        self._task = asyncio.create_task(
            self._run(),
            name="threadline-realtime-subscriber",
        )

    async def stop(self) -> None:
        task = self._task
        self._task = None
        if task is None:
            return

        task.cancel()
        with suppress(asyncio.CancelledError):
            await task

    async def _run(self) -> None:
        while True:
            try:
                await self._consume()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Realtime Redis subscriber failed; reconnecting")
                await asyncio.sleep(1)

    async def _consume(self) -> None:
        redis_client = Redis.from_url(
            self._redis_url,
            decode_responses=True,
        )
        pubsub = redis_client.pubsub()

        try:
            await pubsub.subscribe(self._channel)
            logger.info(
                "Subscribed to realtime Redis channel %s",
                self._channel,
            )

            async for message in pubsub.listen():
                if message.get("type") != "message":
                    continue
                await self._handle_message(message)
        finally:
            try:
                await pubsub.aclose()
            except Exception:
                logger.warning(
                    "Failed to close realtime Redis subscription",
                    exc_info=True,
                )
            finally:
                try:
                    await redis_client.aclose()
                except Exception:
                    logger.warning(
                        "Failed to close realtime Redis client",
                        exc_info=True,
                    )

    async def _handle_message(self, message: dict[str, Any]) -> None:
        raw_payload = message.get("data")
        if isinstance(raw_payload, bytes):
            try:
                raw_payload = raw_payload.decode("utf-8")
            except UnicodeDecodeError:
                logger.warning("Ignoring non-UTF-8 realtime notification")
                return

        if not isinstance(raw_payload, str):
            logger.warning("Ignoring non-text realtime notification")
            return

        try:
            payload = json.loads(raw_payload)
            if not isinstance(payload, dict):
                raise ValueError("Realtime notification must be a JSON object")
            project_id = UUID(str(payload["project_id"]))
        except (KeyError, TypeError, ValueError):
            logger.warning("Ignoring malformed realtime notification")
            return

        await self._manager.broadcast(
            project_id=project_id,
            payload=payload,
        )
