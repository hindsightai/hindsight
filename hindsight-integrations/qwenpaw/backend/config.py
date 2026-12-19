# -*- coding: utf-8 -*-
"""Configuration owned by the Hindsight memory plugin."""

from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, field_validator

CLOUD_URL = "https://api.hindsight.ai"


class HindsightMemoryConfig(BaseModel):
    """Connection, recall and save settings, stored per QwenPaw Agent."""

    model_config = ConfigDict(extra="ignore")

    base_url: str = CLOUD_URL
    api_key: str = ""
    # Empty means one bank per Agent: ``qwenpaw-<agent id>``.
    bank_id: str = ""
    auto_recall: bool = True
    auto_retain: bool = True
    max_results: int = Field(default=10, ge=1, le=50)
    recall_budget: Literal["low", "mid", "high"] = "mid"
    recall_max_tokens: int = Field(default=1024, ge=64, le=32000)
    request_timeout: float = Field(default=15.0, ge=1.0, le=300.0, allow_inf_nan=False)

    @field_validator("base_url")
    @classmethod
    def validate_base_url(cls, value: str) -> str:
        normalized = value.strip() or CLOUD_URL
        parsed = urlparse(normalized)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("Hindsight base_url must be an http(s) URL")
        return normalized.rstrip("/")

    @field_validator("api_key", "bank_id")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return value.strip()

    @property
    def is_cloud(self) -> bool:
        return urlparse(self.base_url).hostname == urlparse(CLOUD_URL).hostname
