from app.features.flow_reconstruction.service import FlowReconstructionService


class RunTimeSourceLinker:
    def __init__(self) -> None:
        self.flow_reconstruction_service = FlowReconstructionService
        