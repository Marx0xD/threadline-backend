import uuid
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.features.flow_reconstruction.models import ReconstructedFlowCase


class ReconstructedFlowCaseRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def persist_case(
        self,
        *,
        project_id: uuid.UUID,
        flow_id: str,
        service_name: str | None,
        environment: str | None,
        terminal_state: str,
        started_at,
        completed_at,
        duration_ms: int | None,
        http_method: str | None,
        http_route: str | None,
        http_status_code: int | None,
        has_error: bool,
        error_count: int,
        db_query_count: int | None,
        db_duration_ms: int | None,
        reconstruction_version: int,
        evidence_event_count: int,
        evidence_hash: str,
        case_file: dict[str, Any],
        case_metadata: dict[str, Any] | None = None,
    ) -> ReconstructedFlowCase:
        flow_case = ReconstructedFlowCase(
            project_id=project_id,
            flow_id=flow_id,
            service_name=service_name,
            environment=environment,
            terminal_state=terminal_state,
            started_at=started_at,
            completed_at=completed_at,
            duration_ms=duration_ms,
            http_method=http_method,
            http_route=http_route,
            http_status_code=http_status_code,
            has_error=has_error,
            error_count=error_count,
            db_query_count=db_query_count,
            db_duration_ms=db_duration_ms,
            reconstruction_version=reconstruction_version,
            evidence_event_count=evidence_event_count,
            evidence_hash=evidence_hash,
            case_file=case_file,
            case_metadata=case_metadata or {},
        )
        self.db.add(flow_case)
        await self.db.flush()
        await self.db.refresh(flow_case)
        await self.db.refresh(flow_case, attribute_names=["project"])
        return flow_case

    async def get_case_by_project_and_flow(
        self,
        *,
        project_id: uuid.UUID,
        flow_id: str,
    ) -> ReconstructedFlowCase | None:
        if flow_id:
            query = (
                select(ReconstructedFlowCase)
                .options(selectinload(ReconstructedFlowCase.project))
                .where(ReconstructedFlowCase.flow_id == flow_id)
                .where(ReconstructedFlowCase.project_id == project_id)
            )
            result = await self.db.execute(query)
            case_files = result.scalars().first()
            if not result:
                None
            return case_files

    async def list_cases_by_project_id(
        self,
        *,
        project_id: uuid.UUID,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ReconstructedFlowCase]:
        query = (
            select(ReconstructedFlowCase)
            .options(selectinload(ReconstructedFlowCase.project))
            .where(ReconstructedFlowCase.project_id == project_id)
            .order_by(ReconstructedFlowCase.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def get_case_by_flow_id(
        self,
        *,
        flow_id: str,
    ) -> ReconstructedFlowCase | None:
        query = (
            select(ReconstructedFlowCase)
            .options(selectinload(ReconstructedFlowCase.project))
            .where(ReconstructedFlowCase.flow_id == flow_id)
        )
        result = await self.db.execute(query)
        return result.scalars().first()

    async def update_case(
        self,
        *,
        case_id: uuid.UUID,
        updates: dict[str, Any],
    ) -> ReconstructedFlowCase | None:
        query = select(ReconstructedFlowCase).where(ReconstructedFlowCase.id == case_id)
        result = await self.db.execute(query)
        recon_case = result.scalar_one_or_none()
        if recon_case is None:
            return None
        allowed_fields = {
            "service_name",
            "environment",
            "terminal_state",
            "started_at",
            "completed_at",
            "duration_ms",
            "http_method",
            "http_route",
            "http_status_code",
            "has_error",
            "error_count",
            "db_query_count",
            "db_duration_ms",
            "reconstruction_version",
            "evidence_event_count",
            "evidence_hash",
            "case_file",
            "case_metadata",
        }
        for field_name, val in updates.items():
            if field_name not in allowed_fields:
                raise ValueError(
                    f"Invalid ReconstructedFlowCase update field: {field_name}"
                )
            setattr(recon_case, field_name, val)

        await self.db.flush()
        await self.db.refresh(recon_case)

        return recon_case

    async def upsert_case(
        self,
        *,
        project_id: uuid.UUID,
        flow_id: str,
        values: dict[str, Any],
    ) -> ReconstructedFlowCase:
        allowed_fields = {
            "service_name",
            "environment",
            "terminal_state",
            "started_at",
            "completed_at",
            "duration_ms",
            "http_method",
            "http_route",
            "http_status_code",
            "has_error",
            "error_count",
            "db_query_count",
            "db_duration_ms",
            "reconstruction_version",
            "evidence_event_count",
            "evidence_hash",
            "case_file",
            "case_metadata",
        }

        invalid_fields = set(values) - allowed_fields
        if invalid_fields:
            raise ValueError(
                f"Invalid ReconstructedFlowCase fields: {sorted(invalid_fields)}"
            )

        query = (
            select(ReconstructedFlowCase)
            .where(ReconstructedFlowCase.project_id == project_id)
            .where(ReconstructedFlowCase.flow_id == flow_id)
        )

        result = await self.db.execute(query)
        row = result.scalar_one_or_none()

        if row is None:
            row = ReconstructedFlowCase(
                project_id=project_id,
                flow_id=flow_id,
            )
        self.db.add(row)

        for field_name, field_value in values.items():
            setattr(row, field_name, field_value)

        await self.db.flush()
        await self.db.refresh(row)
        await self.db.refresh(row, attribute_names=["project"])

        return row

    async def delete_case(
        self,
        *,
        project_id: uuid.UUID,
        flow_id: str,
    ) -> bool:
        try:
            stmt = (
                delete(ReconstructedFlowCase)
                .where(ReconstructedFlowCase.project_id == project_id)
                .where(ReconstructedFlowCase.flow_id == flow_id)
                .returning(ReconstructedFlowCase.id)
            )

            result = await self.db.execute(stmt)
            deleted_id = result.scalar_one_or_none()

            await self.db.flush()

            return deleted_id is not None

        except SQLAlchemyError as exc:
            raise RuntimeError(
                f"Failed to delete reconstructed flow case project_id={project_id}, flow_id={flow_id}"
            ) from exc

    async def get_cases_by_project_and_flow_ids(
        self, flow_ids: list[str], project_id: uuid.UUID
    ) -> list[ReconstructedFlowCase]:
        query = (
            select(ReconstructedFlowCase)
            .options(selectinload(ReconstructedFlowCase.project))
            .where(ReconstructedFlowCase.project_id == project_id)
            .where(ReconstructedFlowCase.flow_id.in_(flow_ids))
        )
        result = await self.db.execute(query)
        flow_cases = result.scalars().all()
        return list(flow_cases)
