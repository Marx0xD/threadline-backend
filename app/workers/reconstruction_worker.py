import asyncio
import hashlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from uuid import UUID

from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import AsyncSession
from taskiq import TaskiqEvents, TaskiqState

from app.database.model_registry import import_all_models
from app.database.session import AsyncSessionLocal, engine
from app.features.flow_diagnostics.dependencies.flow_diagnostic_dep import (
    get_flow_diagnostic_service,
)
from app.features.flow_reconstruction.builder import FlowCaseBuilder
from app.features.flow_reconstruction.job_repository import (
    RECONSTRUCTION_HEARTBEAT_SECONDS,
    RECONSTRUCTION_RECOVERY_SECONDS,
    ReconstructionJobRepository,
)
from app.features.flow_reconstruction.reconstructor import FlowReconstructor
from app.features.flow_reconstruction.service import FlowReconstructionService
from app.features.realtime.publisher import RealtimePublisher
from app.features.runtime_evidence.service import RuntimeEvidenceService
from app.features.source_linking.dependencies.source_linking_coordinator_dep import (
    get_source_linking_coordinator,
)
from app.workers.broker import broker

import_all_models()

logger = logging.getLogger(__name__)


def build_flow_reconstructor(db: AsyncSession) -> FlowReconstructor:
    return FlowReconstructor(
        runtime_evidence_service=RuntimeEvidenceService(db),
        flow_case_service=FlowReconstructionService(db),
        builder=FlowCaseBuilder(),
        source_linking_coordinator=get_source_linking_coordinator(db=db),
        flow_diagnostic_service=get_flow_diagnostic_service(db=db),
    )


@asynccontextmanager
async def _locked_flow_session(
    *,
    project_id: UUID,
    flow_id: str,
) -> AsyncIterator[AsyncSession | None]:
    identity = f"{project_id}:{flow_id}".encode("utf-8")
    digest = hashlib.blake2b(
        identity,
        digest_size=8,
        person=b"threadline-flow",
    ).digest()
    lock_key = int.from_bytes(digest, byteorder="big", signed=True)

    async with engine.connect() as connection:
        result = await connection.execute(
            text("SELECT pg_try_advisory_lock(:lock_key)"),
            {"lock_key": lock_key},
        )
        await connection.commit()
        if not result.scalar_one():
            yield None
            return

        db = AsyncSession(bind=connection, expire_on_commit=False)
        try:
            yield db
        finally:
            try:
                await db.close()
            finally:
                try:
                    result = await connection.execute(
                        text("SELECT pg_advisory_unlock(:lock_key)"),
                        {"lock_key": lock_key},
                    )
                    await connection.commit()
                    if not result.scalar_one():
                        logger.warning(
                            "Reconstruction advisory lock was no longer held "
                            "project_id=%s flow_id=%s",
                            project_id,
                            flow_id,
                        )
                        connection.sync_connection.invalidate()
                except asyncio.CancelledError:
                    connection.sync_connection.invalidate()
                    raise
                except Exception:
                    logger.exception(
                        "Failed to release reconstruction advisory lock "
                        "project_id=%s flow_id=%s",
                        project_id,
                        flow_id,
                    )
                    connection.sync_connection.invalidate()


async def _heartbeat_job(
    *,
    job_id: UUID,
    claim_token: UUID,
) -> None:
    while True:
        await asyncio.sleep(RECONSTRUCTION_HEARTBEAT_SECONDS)
        try:
            async with AsyncSessionLocal() as db:
                async with db.begin():
                    active = await ReconstructionJobRepository(db).heartbeat(
                        job_id=job_id,
                        claim_token=claim_token,
                    )
            if not active:
                return
        except Exception:
            logger.exception(
                "Failed to heartbeat reconstruction job_id=%s",
                job_id,
            )


async def _update_dispatch_metadata(
    *,
    project_id: UUID,
    flow_id: str,
    dispatched: bool,
) -> None:
    try:
        async with AsyncSessionLocal() as db:
            async with db.begin():
                repository = ReconstructionJobRepository(db)
                if dispatched:
                    await repository.record_dispatch(
                        project_id=project_id,
                        flow_id=flow_id,
                    )
                else:
                    await repository.make_dispatch_due(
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


async def _enqueue_reconstruction(
    *,
    project_id: UUID,
    flow_id: str,
) -> None:
    try:
        await build_reconstructed_flow.kiq(
            project_id=str(project_id),
            flow_id=flow_id,
        )
    except Exception:
        logger.exception(
            "Failed to enqueue reconstruction recovery project_id=%s flow_id=%s",
            project_id,
            flow_id,
        )
        await _update_dispatch_metadata(
            project_id=project_id,
            flow_id=flow_id,
            dispatched=False,
        )
        return

    await _update_dispatch_metadata(
        project_id=project_id,
        flow_id=flow_id,
        dispatched=True,
    )


async def _publish_flow_updated(
    *,
    project_id: UUID,
    flow_id: str,
    case_id: UUID,
) -> None:
    publisher: RealtimePublisher | None = None
    try:
        publisher = RealtimePublisher()
        await publisher.publish_flow_updated(
            project_id=project_id,
            flow_id=flow_id,
            case_id=case_id,
        )
    except Exception:
        logger.exception(
            "Failed to publish reconstructed flow notification "
            "project_id=%s flow_id=%s case_id=%s",
            project_id,
            flow_id,
            case_id,
        )
    finally:
        if publisher is not None:
            try:
                await publisher.aclose()
            except Exception:
                logger.warning(
                    "Failed to close realtime publisher",
                    exc_info=True,
                )


@broker.task
async def build_reconstructed_flow(flow_id: str, project_id: str) -> None:
    internal_project_id = UUID(project_id)
    notification: tuple[UUID, str, UUID] | None = None
    needs_follow_up = False

    async with _locked_flow_session(
        project_id=internal_project_id,
        flow_id=flow_id,
    ) as db:
        if db is None:
            return

        async with db.begin():
            job = await ReconstructionJobRepository(db).claim(
                project_id=internal_project_id,
                flow_id=flow_id,
            )
        if job is None:
            return
        job_id = job.id
        claim_token = job.claim_token
        if claim_token is None:
            logger.error("Claimed reconstruction job_id=%s without a token", job_id)
            return

        heartbeat_task = asyncio.create_task(
            _heartbeat_job(
                job_id=job_id,
                claim_token=claim_token,
            ),
            name=f"reconstruction-heartbeat-{job_id}",
        )
        reconstruction_error: Exception | None = None
        try:
            reconstructor = build_flow_reconstructor(db)
            case = await reconstructor.reconstruct_flow(
                flow_id=flow_id,
                project_id=internal_project_id,
            )
            case_identity = inspect(case).identity
            if case_identity is None:
                raise RuntimeError("Reconstructed flow case has no persisted identity")
            notification = (
                internal_project_id,
                flow_id,
                UUID(str(case_identity[0])),
            )
        except Exception as exc:
            reconstruction_error = exc
            logger.exception(
                "Reconstruction failed job_id=%s project_id=%s flow_id=%s",
                job_id,
                internal_project_id,
                flow_id,
            )
        finally:
            heartbeat_task.cancel()
            with suppress(asyncio.CancelledError):
                await heartbeat_task

        try:
            if db.in_transaction():
                await db.rollback()
            async with db.begin():
                repository = ReconstructionJobRepository(db)
                if reconstruction_error is None:
                    finalization_result = await repository.complete(
                        job_id=job_id,
                        claim_token=claim_token,
                    )
                else:
                    finalization_result = await repository.fail(
                        job_id=job_id,
                        claim_token=claim_token,
                        error=reconstruction_error,
                    )
                if finalization_result is None:
                    logger.warning(
                        "Reconstruction claim was no longer current job_id=%s",
                        job_id,
                    )
                else:
                    needs_follow_up = finalization_result
        except Exception:
            logger.exception(
                "Failed to finalize reconstruction job_id=%s",
                job_id,
            )

    if notification is not None:
        await _publish_flow_updated(
            project_id=notification[0],
            flow_id=notification[1],
            case_id=notification[2],
        )

    if needs_follow_up:
        await _enqueue_reconstruction(
            project_id=internal_project_id,
            flow_id=flow_id,
        )


async def _reserve_recovery_jobs() -> list[tuple[UUID, str]]:
    async with AsyncSessionLocal() as db:
        async with db.begin():
            return await ReconstructionJobRepository(db).reserve_recovery_batch()


async def _reconstruction_recovery_loop() -> None:
    while True:
        try:
            jobs = await _reserve_recovery_jobs()
            for project_id, flow_id in jobs:
                await _enqueue_reconstruction(
                    project_id=project_id,
                    flow_id=flow_id,
                )
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Reconstruction recovery scan failed")

        await asyncio.sleep(RECONSTRUCTION_RECOVERY_SECONDS)


@broker.on_event(TaskiqEvents.WORKER_STARTUP)
async def start_reconstruction_recovery(state: TaskiqState) -> None:
    state.reconstruction_recovery_task = asyncio.create_task(
        _reconstruction_recovery_loop(),
        name="reconstruction-recovery",
    )


@broker.on_event(TaskiqEvents.WORKER_SHUTDOWN)
async def stop_reconstruction_recovery(state: TaskiqState) -> None:
    task = getattr(state, "reconstruction_recovery_task", None)
    if task is None:
        return

    task.cancel()
    with suppress(asyncio.CancelledError):
        await task
