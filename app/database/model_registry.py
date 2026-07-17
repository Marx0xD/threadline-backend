def import_all_models() -> None:
    from app.features.flow_reconstruction import models as reconstructed_flow_case
    from app.features.ingestion import models as ingestion_models
    from app.features.source_intelligence import models as source_intelligence_models
    from app.features.threadline_project import models as threadline_project_models

    _ = ingestion_models
    _ = threadline_project_models
    _ = source_intelligence_models
    _ = reconstructed_flow_case
