"""Phase 02 Step 1: versioned typed data contract tests.

Covers JSON round-trip, units, UTC normalization, unknown-version rejection,
strict integer prices, OCC non-inference, quote classification, bar bounds,
option reference metadata and adversarial inputs.
"""
from __future__ import annotations

import unittest
from datetime import datetime, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from pydantic import ValidationError

from broker_snaptrade import parse_occ_symbol
from virtuoso.contracts.v1 import (
    BarV1,
    DataQualityReportV1,
    DeliverableV1,
    InstrumentDefinitionV1,
    OptionChainSnapshotV1,
    OptionContractReferenceV1,
    ProviderHealthV1,
    QuoteV1,
    TradeV1,
)

UTC = timezone.utc
DT = datetime(2026, 12, 7, 15, 0, tzinfo=UTC)


def quote(**overrides):
    base = dict(
        event_id="evt-1",
        instrument_id="OPT:SPY:2026-12-18:C:731",
        provider_id="fixture",
        source_event_utc=DT,
        publication_utc=DT,
        received_utc=DT,
        ingested_utc=DT,
        quality="verified",
        bid_microusd=731_000_000,
        ask_microusd=731_500_000,
        bid_size_contracts=10,
        ask_size_contracts=12,
        venue_or_nbbo="NBBO",
        condition="regular",
        scope="consolidated",
        quote_time_utc=DT,
    )
    return QuoteV1(**{**base, **overrides})


def bar(**overrides):
    base = dict(
        event_id="bar-1",
        instrument_id="EQ:SPY",
        provider_id="fixture",
        source_event_utc=DT,
        received_utc=DT,
        ingested_utc=DT,
        interval_start_utc=datetime(2026, 12, 7, 14, 55, tzinfo=UTC),
        interval_end_utc=DT,
        open_microusd=600_000_000,
        high_microusd=601_000_000,
        low_microusd=599_000_000,
        close_microusd=600_500_000,
        volume_units=1000,
        finality="closed",
    )
    return BarV1(**{**base, **overrides})


def instrument(**overrides):
    base = dict(
        instrument_id="OPT:SPY:2026-12-18:C:731",
        underlying_id="EQ:SPY",
        product_type="option",
        symbol="SPY   261218C00731000",
        currency="USD",
        expiry_utc=datetime(2026, 12, 18, 21, 0, tzinfo=UTC),
        strike_microusd=731_000_000,
        right="call",
        multiplier=Decimal("100"),
        exercise_style="american",
        settlement="physical",
        valid_from_utc=DT,
        metadata_source="fixture-official-product-spec",
        metadata_version="v1",
    )
    return InstrumentDefinitionV1(**{**base, **overrides})


class TestContractRoundTrip(unittest.TestCase):
    def test_quote_json_round_trip_preserves_units_and_utc(self) -> None:
        original = quote()
        payload = original.model_dump(mode="json")
        self.assertEqual(payload["bid_microusd"], 731_000_000)
        self.assertIsInstance(payload["bid_microusd"], int)
        self.assertTrue(payload["received_utc"].endswith("Z"))
        self.assertEqual(QuoteV1.model_validate(payload), original)

    def test_trade_round_trip(self) -> None:
        original = TradeV1(
            event_id="trade-1",
            instrument_id="EQ:SPY",
            provider_id="fixture",
            source_event_utc=DT,
            received_utc=DT,
            ingested_utc=DT,
            price_microusd=600_250_000,
            size_units=100,
            venue="NYSE",
            trade_time_utc=DT,
        )
        payload = original.model_dump(mode="json")
        self.assertEqual(payload["price_microusd"], 600_250_000)
        self.assertEqual(TradeV1.model_validate(payload), original)

    def test_bar_round_trip(self) -> None:
        original = bar()
        self.assertEqual(BarV1.model_validate(original.model_dump(mode="json")), original)

    def test_decimal_multiplier_serializes_as_string(self) -> None:
        original = instrument(multiplier=Decimal("105"))
        payload = original.model_dump(mode="json")
        self.assertEqual(payload["multiplier"], "105")
        self.assertEqual(InstrumentDefinitionV1.model_validate(payload).multiplier, Decimal("105"))


class TestAdversarialValidation(unittest.TestCase):
    def test_unknown_schema_version_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            quote(schema_version="2")

    def test_naive_timestamp_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            quote(received_utc=datetime(2026, 12, 7, 15, 0))

    def test_aware_non_utc_timestamp_normalized(self) -> None:
        et = ZoneInfo("America/New_York")
        local = datetime(2026, 12, 7, 10, 0, tzinfo=et)
        parsed = quote(received_utc=local)
        self.assertEqual(parsed.received_utc, local.astimezone(UTC))
        self.assertEqual(parsed.received_utc.tzinfo, UTC)

    def test_negative_price_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            quote(bid_microusd=-1)

    def test_float_and_bool_prices_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            quote(bid_microusd=731_000_000.0)
        with self.assertRaises(ValidationError):
            quote(bid_microusd=True)

    def test_extra_fields_forbidden(self) -> None:
        with self.assertRaises(ValidationError):
            quote(unexpected_field="not allowed")

    def test_invalid_quality_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            quote(quality="maybe")

    def test_crossed_quote_marked_invalid(self) -> None:
        parsed = quote(bid_microusd=200, ask_microusd=100)
        self.assertEqual(parsed.quality, "invalid")
        self.assertIn("crossed", parsed.flags)

    def test_zero_ask_with_bid_marked_invalid(self) -> None:
        parsed = quote(bid_microusd=100, ask_microusd=0)
        self.assertEqual(parsed.quality, "invalid")
        self.assertIn("zero_ask_with_bid", parsed.flags)

    def test_zero_bid_and_zero_ask_marked_invalid(self) -> None:
        parsed = quote(bid_microusd=0, ask_microusd=0)
        self.assertEqual(parsed.quality, "invalid")
        self.assertIn("no_quote", parsed.flags)

    def test_bar_bounds_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            bar(high_microusd=598_000_000)
        with self.assertRaises(ValidationError):
            bar(low_microusd=602_000_000)
        with self.assertRaises(ValidationError):
            bar(interval_end_utc=bar().interval_start_utc)

    def test_non_finite_decimal_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            instrument(multiplier=Decimal("NaN"))
        with self.assertRaises(ValidationError):
            instrument(multiplier=Decimal("Infinity"))

    def test_invalid_currency_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            instrument(currency="usd")

    def test_validity_window_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            instrument(valid_to_utc=DT)


class TestInstrumentReferenceMetadata(unittest.TestCase):
    def test_occ_parser_does_not_infer_contract_semantics(self) -> None:
        parsed = parse_occ_symbol("SPY   261218C00731000")
        self.assertIsNotNone(parsed)
        for field in ("multiplier", "exercise_style", "settlement", "deliverable"):
            self.assertNotIn(field, parsed)

    def test_multiplier_unknown_by_default(self) -> None:
        definition = instrument(multiplier=None)
        self.assertIsNone(definition.multiplier)

    def test_adjusted_multiplier_comes_from_reference(self) -> None:
        reference = OptionContractReferenceV1(
            occ_symbol="SPY   261218C00731000",
            instrument_id="OPT:SPY:2026-12-18:C:731",
            multiplier=Decimal("105"),
            exercise_style="american",
            settlement="physical",
            deliverable=DeliverableV1(kind="shares", quantity=Decimal("105")),
            expiry_utc=datetime(2026, 12, 18, 21, 0, tzinfo=UTC),
            strike_microusd=731_000_000,
            right="call",
            standard_or_adjusted="adjusted",
            reference_source="fixture-official-product-spec",
            reference_as_of_utc=DT,
            reference_sha256="a" * 64,
        )
        self.assertEqual(reference.multiplier, Decimal("105"))
        self.assertEqual(reference.standard_or_adjusted, "adjusted")

    def test_unknown_exercise_and_settlement_remain_explicit(self) -> None:
        reference = OptionContractReferenceV1(
            occ_symbol="SPY   261218C00731000",
            instrument_id="OPT:SPY:2026-12-18:C:731",
            reference_source="fixture-unknown",
            reference_as_of_utc=DT,
            reference_sha256="b" * 64,
        )
        self.assertIsNone(reference.multiplier)
        self.assertEqual(reference.exercise_style, "unknown")
        self.assertEqual(reference.settlement, "unknown")
        self.assertEqual(reference.deliverable.kind, "unknown")

    def test_metadata_source_required(self) -> None:
        with self.assertRaises(ValidationError):
            instrument(metadata_source="")


class TestSnapshotsAndHealth(unittest.TestCase):
    def test_chain_watermark_cannot_exceed_as_of(self) -> None:
        with self.assertRaises(ValidationError):
            OptionChainSnapshotV1(
                underlying_instrument_id="EQ:SPY",
                snapshot_id="snap-1",
                as_of_utc=DT,
                watermark_utc=datetime(2026, 12, 7, 15, 1, tzinfo=UTC),
                contracts=(quote(),),
                definition_version="v1",
                complete=True,
            )

    def test_complete_snapshot_cannot_list_missing_contracts(self) -> None:
        with self.assertRaises(ValidationError):
            OptionChainSnapshotV1(
                underlying_instrument_id="EQ:SPY",
                snapshot_id="snap-1",
                as_of_utc=DT,
                watermark_utc=DT,
                contracts=(quote(),),
                definition_version="v1",
                complete=True,
                missing_contracts=("OPT:SPY:2026-12-18:C:730",),
            )

    def test_provider_health_rejects_negative_latency(self) -> None:
        with self.assertRaises(ValidationError):
            ProviderHealthV1(
                provider_id="fixture",
                state="healthy",
                checked_at_utc=DT,
                latency_ms_p50=-1,
            )

    def test_data_quality_report_window_and_range(self) -> None:
        with self.assertRaises(ValidationError):
            DataQualityReportV1(
                provider_id="fixture",
                dataset="quotes",
                window_start_utc=DT,
                window_end_utc=DT,
                row_count=0,
            )
        with self.assertRaises(ValidationError):
            DataQualityReportV1(
                provider_id="fixture",
                dataset="quotes",
                window_start_utc=datetime(2026, 12, 7, 14, 0, tzinfo=UTC),
                window_end_utc=DT,
                row_count=0,
                metadata_coverage_pct=101,
            )


if __name__ == "__main__":
    unittest.main()
