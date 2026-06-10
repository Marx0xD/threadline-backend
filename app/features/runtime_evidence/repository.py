from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.features.ingestion.models import RawRuntimeEvent
from sqlalchemy.exc import SQLAlchemyError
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
                f"Failed to fetch runtime events for flow_id={correlation_id}"
            ) from exc

    @staticmethod
    async def get_error_events_by_flow_id(db:AsyncSession,flow_id:str):
        query =  select(RawRuntimeEvent).where(RawRuntimeEvent.flow_id == flow_id).where(RawRuntimeEvent.has_error.is_(True)).order_by(RawRuntimeEvent.event_timestamp.asc())
        results  = await db.execute(query)
        events = list(results.scalars().all())
        return events

