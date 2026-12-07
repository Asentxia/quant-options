"""Common primitives for Virtuoso schema version 1 contracts.

Prices are strict integers in micro-USD; timestamps are timezone-aware UTC;
decimals serialize as strings. Unknown schema versions and extra fields are
rejected rather than coerced.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Annotated, Literal, Optional

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
)

SchemaVersion = Literal["1"]

Quality = Literal[
    "verified",
    "delayed",
    "stale",
    "partial",
    "estimated",
    "invalid",
    "unknown",
]
ProductType = Literal["equity", "etf", "index", "option", "future", "vol_index"]
Right = Literal["call", "put"]
ExerciseStyle = Literal["american", "european", "other", "unknown"]
Settlement = Literal["physical", "cash", "other", "unknown"]
QuoteScope = Literal["consolidated", "venue", "indicative", "unknown"]
BarFinality = Literal["provisional", "closed", "corrected"]
BarAdjustment = Literal["raw", "split_adjusted", "other"]
ProviderState = Literal["healthy", "degraded", "unavailable", "unknown"]


def _to_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamp must be timezone-aware")
    return value.astimezone(timezone.utc)


def _serialize_utc(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _finite_decimal(value: Decimal) -> Decimal:
    if not value.is_finite():
        raise ValueError("decimal must be finite")
    return value


def _serialize_decimal(value: Decimal | None) -> str | None:
    return None if value is None else format(value, "f")


UtcDatetime = Annotated[
    AwareDatetime,
    AfterValidator(_to_utc),
    PlainSerializer(_serialize_utc, return_type=str, when_used="json"),
]
OptionalUtcDatetime = Annotated[
    Optional[AwareDatetime],
    AfterValidator(lambda value: None if value is None else _to_utc(value)),
    PlainSerializer(_serialize_utc, return_type=Optional[str], when_used="json"),
]

# Strict integers in micro-USD. Bools and floats are rejected by Pydantic's
# strict integer validation; signed values are allowed only where explicitly
# named (ledger/P&L fields are not part of this module yet).
NonNegativeMicroUsd = Annotated[int, Field(strict=True, ge=0)]
OptionalNonNegativeMicroUsd = Optional[NonNegativeMicroUsd]

DecimalString = Annotated[
    Decimal,
    AfterValidator(_finite_decimal),
    PlainSerializer(_serialize_decimal, return_type=str, when_used="json"),
]
OptionalDecimalString = Annotated[
    Optional[Decimal],
    AfterValidator(lambda value: None if value is None else _finite_decimal(value)),
    PlainSerializer(_serialize_decimal, return_type=Optional[str], when_used="json"),
]


class ContractModel(BaseModel):
    """Base model: immutable, no extra fields, explicit serialization."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class ObservationEnvelopeV1(ContractModel):
    """Provenance and point-in-time fields common to every observation."""

    event_id: str = Field(min_length=1)
    instrument_id: str = Field(min_length=1)
    provider_id: str = Field(min_length=1)
    source_event_utc: OptionalUtcDatetime = None
    publication_utc: OptionalUtcDatetime = None
    received_utc: UtcDatetime
    ingested_utc: UtcDatetime
    sequence: Optional[int] = Field(default=None, ge=0)
    schema_version: SchemaVersion = "1"
    quality: Quality = "unknown"
    flags: tuple[str, ...] = ()
    raw_payload_sha256: Optional[str] = Field(
        default=None, pattern=r"^[0-9a-f]{64}$"
    )
