"""Case endpoints. Filled in with the full surface in the API step."""

from fastapi import APIRouter

cases_router = APIRouter(prefix="/api/cases", tags=["cases"])
