import logging
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.flow_reconstruction.job_repository import (
    ReconstructionJobRepository,
)
from app.features.indexing_retrieval.enums import ArtifactType
from app.features.indexing_retrieval.indexing_dispatch import IndexingJobDispatcher
from app.features.ingestion.classifier import EventClassifier
from app.features.ingestion.deduplicator import Deduplicator
from app.features.ingestion.extractor import EventExtractor
from app.features.ingestion.normalizer import Normalizer
from app.features.ingestion.repository import IngestionRepository
from app.features.ingestion.models import RawRuntimeEvent
from app.features.ingestion.schemas import EventBatchRequest, SidecarAckResponse
from app.features.ingestion.validators import validate_event_batch
from app.features.threadline_project.service import ThreadlineProjectService
from app.workers.reconstruction_worker import build_reconstructed_flow

logger = logging.getLogger(__name__)


class IngestionService:
    def __init__(
        self,
        db: AsyncSession,
        indexing_job_dispatcher: IndexingJobDispatcher,
    ) -> None:
        self.db = db
        self.repository = IngestionRepository(db)
        self.reconstruction_jobs = ReconstructionJobRepository(db)
        self.indexing_job_dispatcher = indexing_job_dispatcher

    async def ingest_batch(
        self,
        payload: EventBatchRequest,
    ) -> SidecarAckResponse:
        received_count = len(payload.events)

        validation_result = validate_event_batch(payload)

        if not validation_result.valid:
            return SidecarAckResponse(
                accepted=False,
                received_count=received_count,
                failed_count=received_count,
                message="Ingestion rejected because validation failed.",
                errors=[issue.message for issue in validation_result.errors],
            )

        dedupe_result = Deduplicator.deduplicate_events(payload.events)

        classified_events = EventClassifier.classify_events(dedupe_result)

        normalized_events = Normalizer.normalize_classified_events(classified_events)

        extracted_events = EventExtractor.extract_events(
            normalized_events=normalized_events,
            sdk_name=payload.sdk_name,
            sdk_version=payload.sdk_version,
        )

        ingestion_key = None
        saved_events: list[RawRuntimeEvent] = []
        flow_keys: set[tuple[UUID, str]] = set()

        try:
            async with self.db.begin():
                project_service = ThreadlineProjectService(self.db)

                ingestion_key = await project_service.resolve_ingestion_key(
                    payload.project_key
                )

                if ingestion_key is not None:
                    saved_events = await self.repository.save_events(
                        extracted_events=extracted_events,
                        project_id=ingestion_key.project_id_fk,
                        ingestion_key_id=ingestion_key.id,
                    )
                    flow_keys = {
                        (event.project_id, event.flow_id)
                        for event in saved_events
                        if event.flow_id
                    }
                    await self.reconstruction_jobs.request_reconstruction(
                        project_id=ingestion_key.project_id_fk,
                        flow_ids={flow_id for _, flow_id in flow_keys},
                    )

        except IntegrityError as exc:
            return SidecarAckResponse(
                accepted=False,
                received_count=received_count,
                failed_count=received_count,
                message=(
                    "Ingestion failed because one or more events conflicted "
                    "with existing stored events."
                ),
                errors=[str(exc.orig) if exc.orig else str(exc)],
            )

        except Exception as exc:
            return SidecarAckResponse(
                accepted=False,
                received_count=received_count,
                failed_count=received_count,
                message="Ingestion failed while storing events.",
                errors=[str(exc)],
            )

        if ingestion_key is None:
            return SidecarAckResponse(
                accepted=False,
                received_count=received_count,
                failed_count=received_count,
                message="Ingestion rejected because the project key is invalid.",
                errors=["Invalid project key."],
            )

        for project_id, flow_id in sorted(
            flow_keys,
            key=lambda flow_key: (str(flow_key[0]), flow_key[1]),
        ):
            await self._dispatch_reconstruction(
                project_id=project_id,
                flow_id=flow_id,
            )

        duplicate_count = getattr(dedupe_result, "duplicate_count", 0)
        stored_count = len(extracted_events)

        for saved_event in saved_events:
            if not saved_event.has_error:
                continue

            try:
                await self.indexing_job_dispatcher.create_and_enqueue(
                    project_id=saved_event.project_id,
                    artifact_type=ArtifactType.RUNTIME_ERROR,
                    artifact_id=saved_event.id,
                    artifact_path=None,
                )
            except Exception as exc:
                print(
                    f"Failed to dispatch runtime error indexing job "
                    f"for runtime_event_id={saved_event.id}: {exc}"
                )
        for saved_event in saved_events:
            raw_event = saved_event.raw_event
            database_event = raw_event.get("database")
            if not isinstance(database_event, dict):
                continue
            summary = database_event.get("summary")
            scope = database_event.get("scope")
            insight_groups = [
                (
                    "raw_event.database.insights",
                    database_event.get("insights"),
                ),
                (
                    "raw_event.database.summary.insights",
                    summary.get("insights") if isinstance(summary, dict) else None,
                ),
                (
                    "raw_event.database.scope.insights",
                    scope.get("insights") if isinstance(scope, dict) else None,
                ),
            ]
            for path_prefix, insights in insight_groups:
                if not isinstance(insights, list):
                    continue

                for index, _ in enumerate(insights):
                    artifact_path = f"{path_prefix}[{index}]"

                    try:
                        await self.indexing_job_dispatcher.create_and_enqueue(
                            project_id=saved_event.project_id,
                            artifact_type=ArtifactType.DATABASE_INSIGHT,
                            artifact_id=saved_event.id,
                            artifact_path=artifact_path,
                        )
                    except Exception as exc:
                        print(
                            f"Failed to dispatch database insight indexing job "
                            f"for runtime_event_id={saved_event.id} "
                            f"artifact_path={artifact_path}: {exc}"
                        )
        return SidecarAckResponse(
            accepted=True,
            received_count=received_count,
            failed_count=0,
            message=(
                f"Ingestion successful. "
                f"Stored {stored_count} event(s). "
                f"Skipped {duplicate_count} duplicate event(s)."
            ),
            errors=[],
        )

    async def _dispatch_reconstruction(
        self,
        *,
        project_id: UUID,
        flow_id: str,
    ) -> None:
        try:
            await build_reconstructed_flow.kiq(
                flow_id=flow_id,
                project_id=str(project_id),
            )
        except Exception:
            logger.exception(
                "Failed to enqueue reconstruction for project_id=%s flow_id=%s",
                project_id,
                flow_id,
            )
            await self._update_dispatch_metadata(
                project_id=project_id,
                flow_id=flow_id,
                dispatched=False,
            )
            return

        await self._update_dispatch_metadata(
            project_id=project_id,
            flow_id=flow_id,
            dispatched=True,
        )

    async def _update_dispatch_metadata(
        self,
        *,
        project_id: UUID,
        flow_id: str,
        dispatched: bool,
    ) -> None:
        try:
            async with self.db.begin():
                if dispatched:
                    await self.reconstruction_jobs.record_dispatch(
                        project_id=project_id,
                        flow_id=flow_id,
                    )
                else:
                    await self.reconstruction_jobs.make_dispatch_due(
                        project_id=project_id,
                        flow_id=flow_id,
                    )
        except Exception:
            logger.exception(
                "Failed to update reconstruction dispatch metadata "
                "project_id=%s flow_id=%s",
                project_id,
                flow_id,
            )
