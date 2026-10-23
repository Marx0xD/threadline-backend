def import_all_models() -> None:
    from app.features.authentication import model as threadline_user_model
    from app.features.flow_diagnostics import model as flow_diagnostics_models
    from app.features.flow_reconstruction import models as reconstructed_flow_case
    from app.features.indexing_retrieval import models as indexing_retrieval_models
    from app.features.ingestion import models as ingestion_models
    from app.features.source_intelligence import models as source_intelligence_models
    from app.features.source_linking.models import SourceLink as threadline_source_link
    from app.features.threadline_project import models as threadline_project_models

    _ = ingestion_models
    _ = indexing_retrieval_models
    _ = threadline_project_models
    _ = source_intelligence_models
    _ = reconstructed_flow_case
    _ = threadline_source_link
    _ = flow_diagnostics_models
    _ = threadline_user_model
