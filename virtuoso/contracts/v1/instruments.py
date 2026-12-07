"""Instrument and option contract reference contracts (schema version 1).

The OCC symbol encodes root, expiry, right and strike only. Multiplier,
exercise style, settlement and deliverable are reference metadata and remain
unknown unless an authoritative reference record supplies them.
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import Field, model_validator

from virtuoso.contracts.v1.common import (
    ContractModel,
    ExerciseStyle,
    OptionalDecimalString,
    OptionalNonNegativeMicroUsd,
    OptionalUtcDatetime,
    ProductType,
    Right,
    Settlement,
    UtcDatetime,
)


class DeliverableV1(ContractModel):
    kind: Literal["shares", "cash", "other", "unknown"] = "unknown"
    quantity: OptionalDecimalString = None
    instrument_id: Optional[str] = None
    description: Optional[str] = None


class InstrumentDefinitionV1(ContractModel):
    instrument_id: str = Field(min_length=1)
    underlying_id: Optional[str] = None
    product_type: ProductType
    symbol: str = Field(min_length=1)
    vendor_ids: dict[str, str] = Field(default_factory=dict)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    expiry_utc: OptionalUtcDatetime = None
    strike_microusd: OptionalNonNegativeMicroUsd = None
    right: Optional[Right] = None
    multiplier: OptionalDecimalString = None
    exercise_style: ExerciseStyle = "unknown"
    settlement: Settlement = "unknown"
    deliverable: DeliverableV1 = Field(default_factory=DeliverableV1)
    valid_from_utc: UtcDatetime
    valid_to_utc: OptionalUtcDatetime = None
    metadata_source: str = Field(min_length=1)
    metadata_version: str = Field(min_length=1)
    metadata_sha256: Optional[str] = Field(
        default=None, pattern=r"^[0-9a-f]{64}$"
    )

    @model_validator(mode="after")
    def _validity_window(self) -> "InstrumentDefinitionV1":
        if self.valid_to_utc is not None and self.valid_to_utc <= self.valid_from_utc:
            raise ValueError("valid_to_utc must be after valid_from_utc")
        return self


class OptionContractReferenceV1(ContractModel):
    """Authoritative contract metadata joined by OCC symbol/instrument ID."""

    occ_symbol: str = Field(min_length=1)
    instrument_id: str = Field(min_length=1)
    multiplier: OptionalDecimalString = None
    exercise_style: ExerciseStyle = "unknown"
    settlement: Settlement = "unknown"
    deliverable: DeliverableV1 = Field(default_factory=DeliverableV1)
    expiry_utc: OptionalUtcDatetime = None
    strike_microusd: OptionalNonNegativeMicroUsd = None
    right: Optional[Right] = None
    standard_or_adjusted: Literal["standard", "adjusted", "unknown"] = "unknown"
    reference_source: str = Field(min_length=1)
    reference_as_of_utc: UtcDatetime
    reference_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
