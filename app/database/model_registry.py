def import_all_models() -> None:
    from app.features.flow_reconstruction import models as reconstructed_flow_case
    from app.features.ingestion import models as ingestion_models
    from app.features.threadline_project import models as threadline_project_models

    _ = ingestion_models
    _ = threadline_project_models
    _ = reconstructed_flow_case
