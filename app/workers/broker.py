from taskiq_redis import ListQueueBroker

from app.core.config import get_settings

settings = get_settings()

broker = ListQueueBroker(
    url = settings.redis_url,
      socket_timeout=None,
)
