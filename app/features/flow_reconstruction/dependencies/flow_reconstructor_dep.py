from typing import Annotated

from fastapi import Depends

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


def get_flow_reconstructor(
    runtime_evidence_service: RuntimeEvidenceService = Depends(run_time_dep_service),
    flow_case_service: FlowReconstructionService = Depends(
        get_flow_reconstruction_service
    ),
) -> FlowReconstructor:
    return FlowReconstructor(
        runtime_evidence_service=runtime_evidence_service,
        flow_case_service=flow_case_service,
        builder=FlowCaseBuilder(),
    )


FlowReconstructorDep = Annotated[
    FlowReconstructor,
    Depends(get_flow_reconstructor),
]
