# app/main.py

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.router import api_router
from app.features.authentication.config import get_authentication_settings
from app.features.realtime.subscriber import RealtimeSubscriber

authentication_settings = get_authentication_settings()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    subscriber = RealtimeSubscriber()
    app.state.realtime_subscriber = subscriber
    await subscriber.start()

    try:
        yield
    finally:
        await subscriber.stop()


app = FastAPI(
    title="Threadline Backend",
    lifespan=lifespan,
    swagger_ui_init_oauth={
        "clientId": authentication_settings.login_client_id,
        "scopes": "openid",
        "usePkceWithAuthorizationCodeGrant": True,
    },
)

app.include_router(api_router, prefix="/api/v1")
