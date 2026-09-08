from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.indexing_retrieval.enums import ArtifactType
from app.features.indexing_retrieval.indexing_dispatch import IndexingJobDispatcher
from app.features.ingestion.classifier import EventClassifier
from app.features.ingestion.deduplicator import Deduplicator
from app.features.ingestion.extractor import EventExtractor
from app.features.ingestion.normalizer import Normalizer
from app.features.ingestion.repository import IngestionRepository
from app.features.ingestion.schemas import EventBatchRequest, SidecarAckResponse
from app.features.ingestion.validators import validate_event_batch
from app.features.threadline_project.service import ThreadlineProjectService


class IngestionService:
    def __init__(
        self,
        db: AsyncSession,
        indexing_job_dispatcher: IndexingJobDispatcher,
    ) -> None:
        self.db = db
        self.repository = IngestionRepository(db)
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
