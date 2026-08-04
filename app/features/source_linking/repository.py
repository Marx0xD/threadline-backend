import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.features.flow_reconstruction.models import ReconstructedFlowCase
from app.features.source_linking.models import SourceLink


class SourceLinkRepositoryError(Exception):
    """Base error for source-link persistence failures."""


class SourceLinkConstraintError(SourceLinkRepositoryError):
    """Raised when source-link persistence violates a database constraint."""


class SourceLinkRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_reconstructed_flow_case_id(
        self,
        *,
        reconstructed_flow_case_id: uuid.UUID,
    ) -> SourceLink | None:
        """
        Return the source link belonging to one reconstructed flow case.

        Returns None when no source-link row exists.
        """
        try:
            query = select(SourceLink).where(
                SourceLink.reconstructed_flow_case_id == reconstructed_flow_case_id
            )

            result = await self.db.execute(query)

            return result.scalar_one_or_none()

        except SQLAlchemyError as exc:
            raise SourceLinkRepositoryError("Failed to retrieve source link") from exc

    async def get_by_project_and_flow_id(
        self,
        *,
        project_id: uuid.UUID,
        flow_id: str,
    ) -> SourceLink | None:
        """Return one project's persisted source link for a reconstructed flow."""
        try:
            query = (
                select(SourceLink)
                .join(
                    ReconstructedFlowCase,
                    SourceLink.reconstructed_flow_case_id == ReconstructedFlowCase.id,
                )
                .options(
                    selectinload(SourceLink.source_snapshot),
                    selectinload(SourceLink.matched_source_file),
                    selectinload(SourceLink.matched_source_route),
                    selectinload(SourceLink.matched_source_symbol),
                )
                .where(
                    SourceLink.project_id == project_id,
                    ReconstructedFlowCase.project_id == project_id,
                    ReconstructedFlowCase.flow_id == flow_id,
                )
            )

            result = await self.db.execute(query)

            return result.scalar_one_or_none()

        except SQLAlchemyError as exc:
            raise SourceLinkRepositoryError(
                "Failed to retrieve source link by project and flow"
            ) from exc

    async def upsert_for_reconstructed_flow_case(
        self,
        *,
        reconstructed_flow_case_id: uuid.UUID,
        values: dict[str, Any],
    ) -> SourceLink:
        """
        Create or update the source link for one reconstructed flow case.

        Flushes but does not commit.
        """
        try:
            source_link = await self.get_by_reconstructed_flow_case_id(
                reconstructed_flow_case_id=reconstructed_flow_case_id,
            )

            if source_link is None:
                source_link = self._create_source_link(
                    reconstructed_flow_case_id=reconstructed_flow_case_id,
                    values=values,
                )
            else:
                source_link = self._update_source_link(
                    source_link=source_link,
                    values=values,
                )

            await self.db.flush()

            return source_link

        except IntegrityError as exc:
            raise SourceLinkConstraintError(
                "Source link persistence violated a database constraint"
            ) from exc

        except SQLAlchemyError as exc:
            raise SourceLinkRepositoryError("Failed to persist source link") from exc

    def _create_source_link(
        self,
        *,
        reconstructed_flow_case_id: uuid.UUID,
        values: dict[str, Any],
    ) -> SourceLink:
        """
        Construct and add a new SourceLink.

        Does not flush or commit.
        """
        source_link = SourceLink(
            reconstructed_flow_case_id=reconstructed_flow_case_id,
            **values,
        )

        self.db.add(source_link)

        return source_link

    def _update_source_link(
        self,
        *,
        source_link: SourceLink,
        values: dict[str, Any],
    ) -> SourceLink:
        """
        Apply supplied values to an existing SourceLink.

        Does not query, flush, or commit.
        """
        for field_name, value in values.items():
            setattr(source_link, field_name, value)

        return source_link

    async def list_waiting_by_project_and_source_version_key(
        self,
        *,
        project_id: uuid.UUID,
        source_version_key: uuid.UUID,
    ) -> list[SourceLink]:
        """
        Return source links waiting for the exact source snapshot.

        Eager-loads the reconstructed case so the coordinator can access
        its flow_id.
        """
        try:
            query = (
                select(SourceLink)
                .options(
                    selectinload(SourceLink.reconstructed_flow_case),
                )
                .where(
                    SourceLink.project_id == project_id,
                    SourceLink.source_version_key == source_version_key,
                    SourceLink.status == "waiting_snapshot",
                )
                .order_by(SourceLink.created_at.asc())
            )

            result = await self.db.execute(query)

            return list(result.scalars().all())

        except SQLAlchemyError as exc:
            raise SourceLinkRepositoryError(
                "Failed to retrieve source links waiting for snapshot"
            ) from exc
