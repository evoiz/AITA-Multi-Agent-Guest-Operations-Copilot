from pydantic import BaseModel

from src.enums.response_signal import ResponseSignal


class HealthResponse(BaseModel):
    signal: ResponseSignal
    status: str
    app_version: str
    llm_provider: str
