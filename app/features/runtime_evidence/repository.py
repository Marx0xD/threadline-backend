import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.features.ingestion.models import RawRuntimeEvent


class RuntimeEvidenceRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_event_by_project_and_id(
        self,
        *,
        project_id: uuid.UUID,
        event_id: uuid.UUID,
    ) -> RawRuntimeEvent | None:
        try:
            query = select(RawRuntimeEvent).where(
                RawRuntimeEvent.project_id == project_id,
                RawRuntimeEvent.id == event_id,
            )
            result = await self.db.execute(query)
            return result.scalar_one_or_none()
        except SQLAlchemyError as exc:
            raise RuntimeError(
                f"Failed to fetch runtime event for project_id={project_id} "
                f"and event_id={event_id}"
            ) from exc

    async def events_by_project_and_flow_id(
        self,
        *,
        project_id: uuid.UUID,
        flow_id: str,
    ) -> list[RawRuntimeEvent]:
        try:
            query = (
                select(RawRuntimeEvent)
                .where(RawRuntimeEvent.project_id == project_id)
                .where(RawRuntimeEvent.flow_id == flow_id)
                .order_by(
                    RawRuntimeEvent.event_timestamp.asc(),
                    RawRuntimeEvent.received_at.asc(),
                    RawRuntimeEvent.id.asc(),
                )
            )
            results = await self.db.execute(query)
            return list(results.scalars().all())
        except SQLAlchemyError as exc:
            raise RuntimeError(
                f"Failed to fetch runtime events for project_id={project_id} "
                f"and flow_id={flow_id}"
            ) from exc

    async def events_by_project_and_correlation_id(
        self,
        *,
        project_id: uuid.UUID,
        correlation_id: str,
    ) -> list[RawRuntimeEvent]:
        try:
            query = (
                select(RawRuntimeEvent)
                .where(RawRuntimeEvent.project_id == project_id)
                .where(RawRuntimeEvent.correlation_id == correlation_id)
                .order_by(
                    RawRuntimeEvent.event_timestamp.asc(),
                    RawRuntimeEvent.received_at.asc(),
                    RawRuntimeEvent.id.asc(),
                )
            )
            results = await self.db.execute(query)
            events = list(results.scalars().all())
            return events

        except SQLAlchemyError as exc:
            raise RuntimeError(
                f"Failed to fetch runtime events for project_id={project_id} "
                f"and correlation_id={correlation_id}"
            ) from exc

    async def error_events_by_project_and_flow_id(
        self,
        *,
        project_id: uuid.UUID,
        flow_id: str,
    ) -> list[RawRuntimeEvent]:
        try:
            query = (
                select(RawRuntimeEvent)
                .where(RawRuntimeEvent.project_id == project_id)
                .where(RawRuntimeEvent.flow_id == flow_id)
                .where(RawRuntimeEvent.has_error.is_(True))
                .order_by(
                    RawRuntimeEvent.event_timestamp.asc(),
                    RawRuntimeEvent.received_at.asc(),
                    RawRuntimeEvent.id.asc(),
                )
            )
            results = await self.db.execute(query)
            events = list(results.scalars().all())
            return events
        except SQLAlchemyError as exc:
            raise RuntimeError(
                f"Failed to fetch runtime events for project_id={project_id} "
                f"and flow_id={flow_id}"
            ) from exc

    async def recent_flows_by_project_id(
        self,
        *,
        project_id: uuid.UUID,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        try:
            latest_event = aliased(RawRuntimeEvent)

            latest_source_version_key = (
                select(latest_event.source_version_key)
                .where(latest_event.project_id == RawRuntimeEvent.project_id)
                .where(latest_event.flow_id == RawRuntimeEvent.flow_id)
                .where(latest_event.service_name == RawRuntimeEvent.service_name)
                .where(latest_event.environment == RawRuntimeEvent.environment)
                .order_by(
                    latest_event.event_timestamp.desc(),
                    latest_event.received_at.desc(),
                    latest_event.id.desc(),
                )
                .limit(1)
                .correlate(RawRuntimeEvent)
                .scalar_subquery()
            )

            stmt = (
                select(
                    RawRuntimeEvent.flow_id.label("flow_id"),
                    RawRuntimeEvent.service_name.label("service_name"),
                    RawRuntimeEvent.environment.label("environment"),
                    func.min(RawRuntimeEvent.event_timestamp).label("started_at"),
                    func.max(RawRuntimeEvent.event_timestamp).label("last_event_at"),
                    func.count(RawRuntimeEvent.id).label("event_count"),
                    func.bool_or(RawRuntimeEvent.has_error).label("has_error"),
                    func.bool_or(RawRuntimeEvent.is_terminal).label("is_terminal"),
                    latest_source_version_key.label("source_version_key"),
                )
                .where(RawRuntimeEvent.project_id == project_id)
                .where(RawRuntimeEvent.flow_id.is_not(None))
                .group_by(
                    RawRuntimeEvent.project_id,
                    RawRuntimeEvent.flow_id,
                    RawRuntimeEvent.service_name,
                    RawRuntimeEvent.environment,
                )
                .order_by(func.max(RawRuntimeEvent.event_timestamp).desc())
                .limit(limit)
            )

            result = await self.db.execute(stmt)
            return [dict(row) for row in result.mappings().all()]

        except SQLAlchemyError as exc:
            raise RuntimeError(
                f"Failed to fetch recent runtime flows for project_id={project_id}"
            ) from exc
