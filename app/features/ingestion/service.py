from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.ingestion.classifier import EventClassifier
from app.features.ingestion.deduplicator import Deduplicator
from app.features.ingestion.extractor import EventExtractor
from app.features.ingestion.normalizer import Normalizer
from app.features.ingestion.repository import IngestionRepository
from app.features.ingestion.schemas import EventBatchRequest, SidecarAckResponse
from app.features.ingestion.validators import validate_event_batch
from app.features.threadline_project.service import ThreadlineProjectService


class IngestionService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repository = IngestionRepository(db)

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
        project_service = ThreadlineProjectService(self.db)
        ingestion_key = await project_service.resolve_ingestion_key(payload.project_key)
        if ingestion_key is None:
            return SidecarAckResponse(
                accepted=False,
                received_count=received_count,
                failed_count=received_count,
                message="Ingestion rejected because the project key is invalid.",
                errors=["Invalid project key."],
            )

        project_id = ingestion_key.project_id_fk
        dedupe_result = Deduplicator.deduplicate_events(payload.events)

        classified_events = EventClassifier.classify_events(dedupe_result)

        normalized_events = Normalizer.normalize_classified_events(classified_events)

        extracted_events = EventExtractor.extract_events(
            normalized_events=normalized_events,
            sdk_name=payload.sdk_name,
            sdk_version=payload.sdk_version,
        )

        print(
            f"Extracted {extracted_events} event(s) "
            f"from {received_count} received event(s)."
        )

        try:
            async with self.db.begin():
                await self.repository.save_events(
                    extracted_events=extracted_events,
                    project_id=project_id,
                    ingestion_key_id=ingestion_key.id,
                )

        except IntegrityError as exc:
            await self.db.rollback()

            return SidecarAckResponse(
                accepted=False,
                received_count=received_count,
                failed_count=received_count,
                message="Ingestion failed because one or more events conflicted with existing stored events.",
                errors=[str(exc.orig) if exc.orig else str(exc)],
            )

        except Exception as exc:
            await self.db.rollback()

            return SidecarAckResponse(
                accepted=False,
                received_count=received_count,
                failed_count=received_count,
                message="Ingestion failed while storing events.",
                errors=[str(exc)],
            )

        duplicate_count = getattr(dedupe_result, "duplicate_count", 0)
        stored_count = len(extracted_events)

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
