"""Custom CSV independent forecasting router (`/api/forecast/custom`)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status

from app.ml.forecasting import CustomForecastError, parse_and_forecast_custom_csv
from app.schemas import CustomForecastRequest
from app.security import ActorContext, get_current_actor

router = APIRouter(prefix="/api", tags=["Custom Forecast"])


@router.post("/forecast/custom")
def forecast_custom_dataset(
    payload: CustomForecastRequest,
    actor: ActorContext = Depends(get_current_actor),  # noqa: ARG001 - enforces authenticated access
) -> dict[str, Any]:
    """Run independent adaptive forecast on uploaded daily or hourly CSV without saving raw data to DB."""
    try:
        return parse_and_forecast_custom_csv(
            csv_text=payload.csv_text,
            resource=payload.resource,
            building=payload.building,
        )
    except CustomForecastError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
