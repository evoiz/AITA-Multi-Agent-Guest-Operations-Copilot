from pydantic import BaseModel

from src.enums.response_signal import ResponseSignal


class HealthResponse(BaseModel):
    signal: ResponseSignal
    status: str
    app_version: str
    model_mode: str
    agent_model: str
    temporal_connected: bool
