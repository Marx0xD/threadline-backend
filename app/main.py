# app/main.py

from fastapi import FastAPI

from app.api.router import api_router
from app.features.authentication.config import get_authentication_settings

authentication_settings = get_authentication_settings()

app = FastAPI(
    title="Threadline Backend",
    swagger_ui_init_oauth={
        "clientId": authentication_settings.login_client_id,
        "scopes": "openid",
        "usePkceWithAuthorizationCodeGrant": True,
    },
)

app.include_router(api_router, prefix="/api/v1")
