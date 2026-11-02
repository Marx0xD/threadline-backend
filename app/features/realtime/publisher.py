import json
from uuid import UUID

from redis.asyncio import Redis

from app.core.config import get_settings
from app.features.realtime import REALTIME_CHANNEL


class RealtimePublisher:
    def __init__(
        self,
        *,
        redis_url: str | None = None,
        channel: str = REALTIME_CHANNEL,
    ) -> None:
        self._channel = channel
        self._redis = Redis.from_url(
            redis_url or get_settings().redis_url,
            decode_responses=True,
        )

    async def publish_flow_updated(
        self,
        *,
        project_id: UUID,
        flow_id: str,
        case_id: UUID,
    ) -> int:
        notification = {
            "event": "flow.updated",
            "project_id": str(project_id),
            "flow_id": flow_id,
            "case_id": str(case_id),
        }
        return await self._redis.publish(
            self._channel,
            json.dumps(notification, separators=(",", ":")),
        )

    async def aclose(self) -> None:
        await self._redis.aclose()
