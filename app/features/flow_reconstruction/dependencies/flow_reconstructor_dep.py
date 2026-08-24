from typing import Annotated

from fastapi import Depends

from app.features.flow_diagnostics.dependencies.flow_diagnostic_dep import (
    FlowDiagnosticServiceDep,
)
from app.features.flow_reconstruction.builder import FlowCaseBuilder
from app.features.flow_reconstruction.dependencies.flow_reconstruction_service_dep import (
    get_flow_reconstruction_service,
)
from app.features.flow_reconstruction.reconstructor import FlowReconstructor
from app.features.flow_reconstruction.service import FlowReconstructionService
from app.features.runtime_evidence.dependencies.runtime_evidence_service_dep import (
    run_time_dep_service,
)
from app.features.runtime_evidence.service import RuntimeEvidenceService
from app.features.source_linking.dependencies.source_linking_coordinator_dep import (
    SourceLinkingCoordinatorDep,
)


def get_flow_reconstructor(
    source_linking_coordinator: SourceLinkingCoordinatorDep,
    flow_diagnostic_service: FlowDiagnosticServiceDep,
    runtime_evidence_service: RuntimeEvidenceService = Depends(run_time_dep_service),
    flow_case_service: FlowReconstructionService = Depends(
        get_flow_reconstruction_service
    ),
) -> FlowReconstructor:
    return FlowReconstructor(
        runtime_evidence_service=runtime_evidence_service,
        flow_case_service=flow_case_service,
        builder=FlowCaseBuilder(),
        source_linking_coordinator=source_linking_coordinator,
        flow_diagnostic_service=flow_diagnostic_service,
    )


FlowReconstructorDep = Annotated[
    FlowReconstructor,
    Depends(get_flow_reconstructor),
]
