"""Read only health endpoint for the local operator."""

from typing import Annotated, Literal, cast

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from cryptomus_ai import __version__
from cryptomus_ai.config import Settings

router = APIRouter(prefix="/health", tags=["health"])


def app_settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


AppSettings = Annotated[Settings, Depends(app_settings)]


class HealthResponse(BaseModel):
    status: Literal["ok"]
    mode: Literal["paper", "live"]
    version: str


@router.get("", response_model=HealthResponse)
async def health(settings: AppSettings) -> HealthResponse:
    return HealthResponse(status="ok", mode=settings.trading_mode, version=__version__)
