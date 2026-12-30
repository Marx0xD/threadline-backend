import uuid

from app.features.flow_reconstruction.builder import FlowCaseBuilder
from app.features.flow_reconstruction.models import ReconstructedFlowCase
from app.features.flow_reconstruction.service import FlowReconstructionService
from app.features.flow_diagnostics.service import FlowDiagnosticService
from app.features.runtime_evidence.service import RuntimeEvidenceService
from app.features.source_linking.coordinator import SourceLinkingCoordinator


class FlowEvidenceNotFoundError(RuntimeError):
    pass


class FlowReconstructor:
    def __init__(
        self,
        *,
        runtime_evidence_service: RuntimeEvidenceService,
        flow_case_service: FlowReconstructionService,
        builder: FlowCaseBuilder,
        source_linking_coordinator: SourceLinkingCoordinator,
        flow_diagnostic_service: FlowDiagnosticService,
    ) -> None:
        self.runtime_evidence_service = runtime_evidence_service
        self.flow_case_service = flow_case_service
        self.builder = builder
        self.source_linking_coordinator = source_linking_coordinator
        self.flow_diagnostic_service = flow_diagnostic_service

    async def reconstruct_flow(
        self,
        *,
        project_id: uuid.UUID,
        flow_id: str,
    ) -> ReconstructedFlowCase:
        events = await self.runtime_evidence_service.get_events_by_project_and_flow_id(
            project_id=project_id,
            flow_id=flow_id,
        )

        if not events:
            raise FlowEvidenceNotFoundError(
                f"No runtime events found for flow_id={flow_id}"
            )

        case_values = self.builder.build_case_values(
            project_id=project_id,
            flow_id=flow_id,
            events=events,
        )

        reconstructed_flow_case = await self.flow_case_service.upsert_case(
            project_id=project_id,
            flow_id=flow_id,
            values=case_values,
        )

        await self.source_linking_coordinator.handle_reconstructed_case_ready(
            project_id=project_id,
            flow_id=flow_id,
        )

        await self.flow_diagnostic_service.diagnose_flow(
            project_id=project_id,
            flow_id=flow_id,
        )

        return reconstructed_flow_case

    async def reconstruct_many_flows(
        self,
        *,
        project_id: uuid.UUID,
        flow_ids: list[str],
    ) -> list[ReconstructedFlowCase]:
        reconstructed_cases: list[ReconstructedFlowCase] = []

        for flow_id in flow_ids:
            reconstructed_case = await self.reconstruct_flow(
                project_id=project_id,
                flow_id=flow_id,
            )
            reconstructed_cases.append(reconstructed_case)

        return reconstructed_cases

    async def get_or_reconstruct_flow(
        self,
        *,
        project_id: uuid.UUID,
        flow_id: str,
    ) -> ReconstructedFlowCase:
        case = await self.flow_case_service.get_case_by_project_and_flow(
            project_id=project_id,
            flow_id=flow_id,
        )

        if case is None:
            return await self.reconstruct_flow(
                project_id=project_id,
                flow_id=flow_id,
            )

        await self.source_linking_coordinator.handle_reconstructed_case_ready(
            project_id=case.project_id,
            flow_id=case.flow_id,
        )
        await self.flow_diagnostic_service.diagnose_flow(
            project_id=project_id,
            flow_id=flow_id,
        )


        return case

    async def get_or_reconstruct_many_flows(
        self,
        *,
        project_id: uuid.UUID,
        flow_ids: list[str],
    ) -> list[ReconstructedFlowCase]:
        cached_cases = await self.flow_case_service.get_cases_by_project_and_flow_ids(
            project_id=project_id,
            flow_ids=flow_ids,
        )

        cases_by_flow_id = {case.flow_id: case for case in cached_cases}

        for case in cached_cases:
            await self.source_linking_coordinator.handle_reconstructed_case_ready(
                project_id=case.project_id,
                flow_id=case.flow_id,
            )
            await self.flow_diagnostic_service.diagnose_flow(
                project_id=case.project_id,
                flow_id=case.flow_id
            )

        for flow_id in flow_ids:
            if flow_id not in cases_by_flow_id:
                cases_by_flow_id[flow_id] = await self.reconstruct_flow(
                    project_id=project_id,
                    flow_id=flow_id,
                )

        return [cases_by_flow_id[flow_id] for flow_id in flow_ids]
