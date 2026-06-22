from app.features.ingestion.router import router
from app.features.ingestion.schemas import SidecarAckResponse


def test_ingestion_route_uses_api_response_contract() -> None:
    routes_by_path = {route.path: route for route in router.routes}

    assert (
        routes_by_path["/ingest/"]
        .response_model.model_fields["data"]
        .annotation
        == SidecarAckResponse
    )
