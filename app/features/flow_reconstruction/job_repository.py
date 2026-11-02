import uuid
from datetime import timedelta

from sqlalchemy import and_, case, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.time import utc_now
from app.features.flow_reconstruction.models import ReconstructionJob

PENDING = "pending"
RUNNING = "running"
COMPLETED = "completed"
FAILED = "failed"

MAX_RECONSTRUCTION_ATTEMPTS = 3
RECONSTRUCTION_LEASE_SECONDS = 120
RECONSTRUCTION_HEARTBEAT_SECONDS = 30
RECONSTRUCTION_RECOVERY_SECONDS = 10
RECONSTRUCTION_DISPATCH_COOLDOWN_SECONDS = 30
RECONSTRUCTION_INITIAL_DISPATCH_GRACE_SECONDS = 10


class ReconstructionJobRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def request_reconstruction(
        self,
        *,
        project_id: uuid.UUID,
        flow_ids: set[str],
    ) -> None:
        if not flow_ids:
            return

        now = utc_now()
        next_dispatch_at = now + timedelta(
            seconds=RECONSTRUCTION_INITIAL_DISPATCH_GRACE_SECONDS
        )
        values = [
            {
                "project_id": project_id,
                "flow_id": flow_id,
                "status": PENDING,
                "requested_revision": 1,
                "completed_revision": 0,
                "attempts": 0,
                "revision_attempts": 0,
                "available_at": now,
                "next_dispatch_at": next_dispatch_at,
                "created_at": now,
                "updated_at": now,
            }
            for flow_id in sorted(flow_ids)
        ]

        insert_statement = insert(ReconstructionJob).values(values)
        was_running = ReconstructionJob.status == RUNNING
        statement = insert_statement.on_conflict_do_update(
            constraint="uq_reconstruction_job_project_flow",
            set_={
                "status": case(
                    (was_running, RUNNING),
                    else_=PENDING,
                ),
                "requested_revision": ReconstructionJob.requested_revision + 1,
                "processing_revision": case(
                    (was_running, ReconstructionJob.processing_revision),
                    else_=None,
                ),
                "revision_attempts": 0,
                "claim_token": case(
                    (was_running, ReconstructionJob.claim_token),
                    else_=None,
                ),
                "started_at": case(
                    (was_running, ReconstructionJob.started_at),
                    else_=None,
                ),
                "heartbeat_at": case(
                    (was_running, ReconstructionJob.heartbeat_at),
                    else_=None,
                ),
                "lease_expires_at": case(
                    (was_running, ReconstructionJob.lease_expires_at),
                    else_=None,
                ),
                "available_at": now,
                "last_dispatched_at": None,
                "next_dispatch_at": next_dispatch_at,
                "failed_at": None,
                "last_error": None,
                "updated_at": now,
            },
        )
        await self.db.execute(statement)

    async def claim(
        self,
        *,
        project_id: uuid.UUID,
        flow_id: str,
        max_attempts: int = MAX_RECONSTRUCTION_ATTEMPTS,
    ) -> ReconstructionJob | None:
        now = utc_now()
        lease_expires_at = now + timedelta(seconds=RECONSTRUCTION_LEASE_SECONDS)
        claim_token = uuid.uuid4()

        eligible = or_(
            and_(
                ReconstructionJob.status == PENDING,
                ReconstructionJob.available_at <= now,
            ),
            and_(
                ReconstructionJob.status == FAILED,
                ReconstructionJob.available_at <= now,
            ),
            and_(
                ReconstructionJob.status == RUNNING,
                ReconstructionJob.lease_expires_at.is_not(None),
                ReconstructionJob.lease_expires_at <= now,
            ),
        )

        statement = (
            update(ReconstructionJob)
            .where(ReconstructionJob.project_id == project_id)
            .where(ReconstructionJob.flow_id == flow_id)
            .where(eligible)
            .where(ReconstructionJob.revision_attempts < max_attempts)
            .values(
                status=RUNNING,
                processing_revision=ReconstructionJob.requested_revision,
                attempts=ReconstructionJob.attempts + 1,
                revision_attempts=ReconstructionJob.revision_attempts + 1,
                claim_token=claim_token,
                started_at=now,
                heartbeat_at=now,
                lease_expires_at=lease_expires_at,
                next_dispatch_at=lease_expires_at,
                failed_at=None,
                last_error=None,
                updated_at=now,
            )
            .returning(ReconstructionJob)
        )
        result = await self.db.execute(statement)
        return result.scalar_one_or_none()

    async def heartbeat(
        self,
        *,
        job_id: uuid.UUID,
        claim_token: uuid.UUID,
    ) -> bool:
        now = utc_now()
        statement = (
            update(ReconstructionJob)
            .where(ReconstructionJob.id == job_id)
            .where(ReconstructionJob.status == RUNNING)
            .where(ReconstructionJob.claim_token == claim_token)
            .values(
                heartbeat_at=now,
                lease_expires_at=now + timedelta(seconds=RECONSTRUCTION_LEASE_SECONDS),
                updated_at=now,
            )
        )
        result = await self.db.execute(statement)
        return bool(result.rowcount)

    async def complete(
        self,
        *,
        job_id: uuid.UUID,
        claim_token: uuid.UUID,
    ) -> bool | None:
        job = await self._get_claimed_job_for_update(
            job_id=job_id,
            claim_token=claim_token,
        )
        if job is None or job.processing_revision is None:
            return None

        now = utc_now()
        processed_revision = job.processing_revision
        job.completed_revision = max(job.completed_revision, processed_revision)
        job.completed_at = now
        job.claim_token = None
        job.lease_expires_at = None
        job.failed_at = None
        job.last_error = None
        job.updated_at = now

        needs_follow_up = job.requested_revision > processed_revision
        if needs_follow_up:
            job.status = PENDING
            job.available_at = now
            job.next_dispatch_at = now
        else:
            job.status = COMPLETED
            job.next_dispatch_at = None

        await self.db.flush()
        return needs_follow_up

    async def fail(
        self,
        *,
        job_id: uuid.UUID,
        claim_token: uuid.UUID,
        error: Exception | str,
        max_attempts: int = MAX_RECONSTRUCTION_ATTEMPTS,
    ) -> bool | None:
        job = await self._get_claimed_job_for_update(
            job_id=job_id,
            claim_token=claim_token,
        )
        if job is None or job.processing_revision is None:
            return None

        now = utc_now()
        job.claim_token = None
        job.lease_expires_at = None
        job.failed_at = now
        job.last_error = str(error)[:8000]
        job.updated_at = now

        if job.requested_revision > job.processing_revision:
            job.status = PENDING
            job.available_at = now
            job.next_dispatch_at = now
            needs_immediate_follow_up = True
        else:
            job.status = FAILED
            needs_immediate_follow_up = False
            if job.revision_attempts < max_attempts:
                retry_delay = min(
                    60,
                    5 * (2 ** max(0, job.revision_attempts - 1)),
                )
                retry_at = now + timedelta(seconds=retry_delay)
                job.available_at = retry_at
                job.next_dispatch_at = retry_at
            else:
                job.next_dispatch_at = None

        await self.db.flush()
        return needs_immediate_follow_up

    async def record_dispatch(
        self,
        *,
        project_id: uuid.UUID,
        flow_id: str,
    ) -> None:
        now = utc_now()
        await self.db.execute(
            update(ReconstructionJob)
            .where(ReconstructionJob.project_id == project_id)
            .where(ReconstructionJob.flow_id == flow_id)
            .where(ReconstructionJob.status.in_((PENDING, FAILED)))
            .values(
                last_dispatched_at=now,
                next_dispatch_at=now
                + timedelta(seconds=RECONSTRUCTION_DISPATCH_COOLDOWN_SECONDS),
                updated_at=now,
            )
        )

    async def make_dispatch_due(
        self,
        *,
        project_id: uuid.UUID,
        flow_id: str,
    ) -> None:
        now = utc_now()
        await self.db.execute(
            update(ReconstructionJob)
            .where(ReconstructionJob.project_id == project_id)
            .where(ReconstructionJob.flow_id == flow_id)
            .where(ReconstructionJob.status.in_((PENDING, FAILED)))
            .values(next_dispatch_at=now, updated_at=now)
        )

    async def reserve_recovery_batch(
        self,
        *,
        limit: int = 100,
        max_attempts: int = MAX_RECONSTRUCTION_ATTEMPTS,
    ) -> list[tuple[uuid.UUID, str]]:
        now = utc_now()

        await self.db.execute(
            update(ReconstructionJob)
            .where(ReconstructionJob.status == RUNNING)
            .where(ReconstructionJob.lease_expires_at.is_not(None))
            .where(ReconstructionJob.lease_expires_at <= now)
            .where(ReconstructionJob.revision_attempts >= max_attempts)
            .where(
                ReconstructionJob.requested_revision
                <= func.coalesce(
                    ReconstructionJob.processing_revision,
                    ReconstructionJob.requested_revision,
                )
            )
            .values(
                status=FAILED,
                claim_token=None,
                lease_expires_at=None,
                failed_at=now,
                last_error="Worker lease expired after maximum attempts",
                next_dispatch_at=None,
                updated_at=now,
            )
        )

        eligible = or_(
            and_(
                ReconstructionJob.status == PENDING,
                ReconstructionJob.available_at <= now,
            ),
            and_(
                ReconstructionJob.status == FAILED,
                ReconstructionJob.available_at <= now,
                ReconstructionJob.revision_attempts < max_attempts,
            ),
            and_(
                ReconstructionJob.status == RUNNING,
                ReconstructionJob.lease_expires_at.is_not(None),
                ReconstructionJob.lease_expires_at <= now,
                ReconstructionJob.revision_attempts < max_attempts,
            ),
        )
        statement = (
            select(ReconstructionJob)
            .where(eligible)
            .where(ReconstructionJob.next_dispatch_at.is_not(None))
            .where(ReconstructionJob.next_dispatch_at <= now)
            .order_by(
                ReconstructionJob.next_dispatch_at.asc(),
                ReconstructionJob.updated_at.asc(),
            )
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        result = await self.db.execute(statement)
        jobs = list(result.scalars().all())

        next_dispatch_at = now + timedelta(
            seconds=RECONSTRUCTION_DISPATCH_COOLDOWN_SECONDS
        )
        for job in jobs:
            job.last_dispatched_at = now
            job.next_dispatch_at = next_dispatch_at
            job.updated_at = now

        await self.db.flush()
        return [(job.project_id, job.flow_id) for job in jobs]

    async def _get_claimed_job_for_update(
        self,
        *,
        job_id: uuid.UUID,
        claim_token: uuid.UUID,
    ) -> ReconstructionJob | None:
        result = await self.db.execute(
            select(ReconstructionJob)
            .where(ReconstructionJob.id == job_id)
            .where(ReconstructionJob.status == RUNNING)
            .where(ReconstructionJob.claim_token == claim_token)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return result.scalar_one_or_none()
