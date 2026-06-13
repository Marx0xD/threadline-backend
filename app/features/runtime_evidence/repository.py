from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select,func
from app.features.ingestion.models import RawRuntimeEvent
from sqlalchemy.exc import SQLAlchemyError
from typing import Any
class RuntimeEvidenceRepository:
    @staticmethod
    async def events_by_flow_id(db:AsyncSession,flow_id:str)-> list[RawRuntimeEvent]:
        try:
            query =  select(RawRuntimeEvent).where(RawRuntimeEvent.flow_id == flow_id).order_by(RawRuntimeEvent.event_timestamp.asc())
            results  = await db.execute(query)
            events = list(results.scalars().all())
            return events

        except SQLAlchemyError as exc:
            raise RuntimeError(
                f"Failed to fetch runtime events for flow_id={flow_id}"
            ) from exc

    @staticmethod
    async def events_by_corr_id(db:AsyncSession,correlation_id:str)-> list[RawRuntimeEvent]:
        try:
            query =  select(RawRuntimeEvent).where(RawRuntimeEvent.correlation_id == correlation_id).order_by(RawRuntimeEvent.event_timestamp.asc())
            results  = await db.execute(query)
            events = list(results.scalars().all())
            return events

        except SQLAlchemyError as exc:
            raise RuntimeError(
                f"Failed to fetch runtime events for correlation_id={correlation_id}"
            ) from exc

    @staticmethod
    async def get_error_events_by_flow_id(db:AsyncSession,flow_id:str)->list[RawRuntimeEvent]:
        try:
            query =  select(RawRuntimeEvent).where(RawRuntimeEvent.flow_id == flow_id).where(RawRuntimeEvent.has_error.is_(True)).order_by(RawRuntimeEvent.event_timestamp.asc())
            results  = await db.execute(query)
            events = list(results.scalars().all())
            return events
        except SQLAlchemyError as exc:
            raise RuntimeError(
                f"Failed to fetch runtime events for flow_id={flow_id}"
            ) from exc

    @staticmethod
    async def get_recent_flows(
        db: AsyncSession,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        try:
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
            )
            .where(RawRuntimeEvent.flow_id.is_not(None))
            .group_by(
                RawRuntimeEvent.flow_id,
                RawRuntimeEvent.service_name,
                RawRuntimeEvent.environment,
            )
            .order_by(func.max(RawRuntimeEvent.event_timestamp).desc())
            .limit(limit)
        )

            result = await db.execute(stmt)
            return [dict(row) for row in result.mappings().all()]
        except SQLAlchemyError as exc:
            raise RuntimeError(
                "Failed to fetch recent runtime flows"
            ) from exc
