from .schemas import ThreadlineEvent


class Deduplicator:
    @staticmethod
    def deduplicate_events(events: list[ThreadlineEvent]) -> list[ThreadlineEvent]:
        seen_event = set()
        unique_events = []
        for event in events:
            if event.event_id not in seen_event:
                unique_events.append(event)
                seen_event.add(event.event_id)
        return unique_events
