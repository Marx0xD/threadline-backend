from fastapi import APIRouter,Body
from .validators import validate_event_batch
from app.features.ingestion.deduplicator import deduplicater
from app.features.ingestion.schemas import EventBatchRequest 
from app.features.ingestion.classifier import classify_events, ClassifiedEvent  
router = APIRouter(prefix="/ingest", tags=["Ingestion"])

@router.post("/")
async def ingest_data(payload: EventBatchRequest  = Body(...)):
    # Placeholder for data ingestion logic
    validated_payload = validate_event_batch(payload)
    if not validated_payload or not validated_payload.valid:
        print({"message": "Invalid data format"})
    deduplicated_events = deduplicater.deduplicate_events(payload.events)
    classified_events = classify_events(deduplicated_events)
    ##ready to be mvoed on to the next step
    print("Data received for ingestion:", classified_events)
    return {"message": "Data ingestion successful"}
