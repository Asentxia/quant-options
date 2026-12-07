"""Market observation contracts (schema version 1).

Invalid quotes are retained with quality="invalid" and machine-readable flags;
they are never used as executable marks or fills.
"""
from __future__ import annotations

from typing import Optional

from pydantic import Field, model_validator

from virtuoso.contracts.v1.common import (
    BarAdjustment,
    BarFinality,
    ContractModel,
    NonNegativeMicroUsd,
    ObservationEnvelopeV1,
    OptionalUtcDatetime,
    QuoteScope,
    UtcDatetime,
)


class QuoteV1(ObservationEnvelopeV1):
    bid_microusd: NonNegativeMicroUsd
    ask_microusd: NonNegativeMicroUsd
    bid_size_contracts: Optional[int] = Field(default=None, ge=0)
    ask_size_contracts: Optional[int] = Field(default=None, ge=0)
    venue_or_nbbo: str = Field(min_length=1)
    condition: str = "unknown"
    scope: QuoteScope = "unknown"
    quote_time_utc: OptionalUtcDatetime = None

    @model_validator(mode="before")
    @classmethod
    def _classify_quote(cls, data):
        """Classify crossed/zero quotes before construction.

        Top-level ``after`` validators cannot replace ``self`` when validating
        via ``__init__``; a ``before`` validator keeps the model frozen while
        still recording ``quality="invalid"`` and machine-readable flags.
        """
        if not isinstance(data, dict):
            return data
        bid = data.get("bid_microusd")
        ask = data.get("ask_microusd")
        if not isinstance(bid, int) or not isinstance(ask, int):
            return data
        flags = set(data.get("flags") or ())
        quality = data.get("quality", "unknown")
        if ask < bid:
            flags.add("crossed")
            quality = "invalid"
        if ask == 0 and bid > 0:
            flags.add("zero_ask_with_bid")
            quality = "invalid"
        if bid == 0 and ask == 0:
            flags.add("no_quote")
            quality = "invalid"
        if quality != data.get("quality") or flags != set(data.get("flags") or ()):
            updated = dict(data)
            updated["quality"] = quality
            updated["flags"] = tuple(sorted(flags))
            return updated
        return data


class TradeV1(ObservationEnvelopeV1):
    price_microusd: NonNegativeMicroUsd
    size_units: int = Field(ge=0)
    venue: str = Field(min_length=1)
    conditions: tuple[str, ...] = ()
    trade_time_utc: OptionalUtcDatetime = None


class BarV1(ObservationEnvelopeV1):
    interval_start_utc: UtcDatetime
    interval_end_utc: UtcDatetime
    open_microusd: NonNegativeMicroUsd
    high_microusd: NonNegativeMicroUsd
    low_microusd: NonNegativeMicroUsd
    close_microusd: NonNegativeMicroUsd
    volume_units: Optional[int] = Field(default=None, ge=0)
    finality: BarFinality = "provisional"
    adjustment: BarAdjustment = "raw"
    source_revision: Optional[str] = None

    @model_validator(mode="after")
    def _bar_bounds(self) -> "BarV1":
        if self.interval_end_utc <= self.interval_start_utc:
            raise ValueError("interval_end_utc must be after interval_start_utc")
        if self.high_microusd < max(
            self.open_microusd, self.close_microusd, self.low_microusd
        ):
            raise ValueError("high_microusd must be >= open, close and low")
        if self.low_microusd > min(
            self.open_microusd, self.close_microusd, self.high_microusd
        ):
            raise ValueError("low_microusd must be <= open, close and high")
        return self


class OptionChainSnapshotV1(ContractModel):
    underlying_instrument_id: str = Field(min_length=1)
    snapshot_id: str = Field(min_length=1)
    as_of_utc: UtcDatetime
    watermark_utc: UtcDatetime
    contracts: tuple[QuoteV1, ...] = ()
    definition_version: str = Field(min_length=1)
    complete: bool = False
    missing_contracts: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _snapshot_consistency(self) -> "OptionChainSnapshotV1":
        if self.watermark_utc > self.as_of_utc:
            raise ValueError("watermark_utc must not be after as_of_utc")
        if self.complete and self.missing_contracts:
            raise ValueError("complete snapshot cannot list missing contracts")
        return self
