"""Provider health and data-quality contracts (schema version 1)."""
from __future__ import annotations

from typing import Optional

from pydantic import Field, model_validator

from virtuoso.contracts.v1.common import (
    ContractModel,
    OptionalUtcDatetime,
    ProviderState,
    UtcDatetime,
)


class ProviderHealthV1(ContractModel):
    provider_id: str = Field(min_length=1)
    state: ProviderState = "unknown"
    checked_at_utc: UtcDatetime
    last_success_utc: OptionalUtcDatetime = None
    consecutive_failures: int = Field(default=0, ge=0)
    latency_ms_p50: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    latency_ms_p95: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    reason_codes: tuple[str, ...] = ()


class DataQualityReportV1(ContractModel):
    provider_id: str = Field(min_length=1)
    dataset: str = Field(min_length=1)
    window_start_utc: UtcDatetime
    window_end_utc: UtcDatetime
    row_count: int = Field(ge=0)
    duplicate_count: int = Field(default=0, ge=0)
    invalid_count: int = Field(default=0, ge=0)
    missing_intervals: tuple[str, ...] = ()
    quote_age_ms_p50: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    quote_age_ms_p95: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    metadata_coverage_pct: Optional[float] = Field(
        default=None, ge=0, le=100, allow_inf_nan=False
    )
    revisions: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def _window(self) -> "DataQualityReportV1":
        if self.window_end_utc <= self.window_start_utc:
            raise ValueError("window_end_utc must be after window_start_utc")
        return self
