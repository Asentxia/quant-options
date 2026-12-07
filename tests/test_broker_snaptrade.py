from __future__ import annotations

import unittest
from types import SimpleNamespace

import broker_snaptrade as bs


class TestBrokerSnaptrade(unittest.TestCase):
    def test_parse_occ_symbol_standard(self) -> None:
        parsed = bs.parse_occ_symbol("SPY   261211C00731000")
        self.assertIsNotNone(parsed)
        assert parsed is not None
        self.assertEqual(parsed["ticker"], "SPY")
        self.assertEqual(parsed["expiry"], "2026-12-11")
        self.assertEqual(parsed["option_type"], "CALL")
        self.assertEqual(parsed["strike"], 731.0)
        self.assertEqual(parsed["contract_label"], "731C 12/11")
        self.assertEqual(parsed["moomoo_code"], "US.SPY261211C731000")
        self.assertEqual(parsed["uw_symbol"], "SPY261211C00731000")

    def test_parse_occ_symbol_fractional_strike(self) -> None:
        parsed = bs.parse_occ_symbol("AMD   261218P00445500")
        self.assertIsNotNone(parsed)
        assert parsed is not None
        self.assertEqual(parsed["strike"], 445.5)
        self.assertEqual(parsed["contract_label"], "445.5P 12/18")

    def test_normalize_balance_v2_nullable_fields_and_multicurrency(self) -> None:
        raw = {
            "net_value": {"amount": "15234.50", "currency": {"code": "USD"}},
            "cash": [
                {"amount": "4100.25", "currency": {"code": "USD"}},
                {"amount": "500.00", "currency": {"code": "CAD"}},
            ],
            "buying_power": None,
            "margin": None,
            "data_freshness": "REALTIME",
        }
        norm = bs.normalize_balance_v2(raw)
        self.assertEqual(norm["net_value"], {"amount": 15234.5, "currency": "USD"})
        self.assertEqual(len(norm["cash"]), 2)
        self.assertEqual(norm["cash"][1], {"currency": "CAD", "amount": 500.0})
        self.assertIsNone(norm["buying_power"])
        self.assertIsNone(norm["margin"])
        self.assertEqual(norm["data_freshness"], "REALTIME")

    def test_normalize_balance_v2_live_robinhood_shape(self) -> None:
        raw = {
            "net_value": {"amount": "15888.4", "currency": "USD"},
            "cash": [{"currency": "USD", "amount": "12788.56"}],
            "buying_power": [{"currency": "USD", "amount": "12788.56", "basis": "margin"}],
            "margin": {"loan_balances": []},
            "data_freshness": {"as_of": "2026-12-03T16:55:38Z"},
        }
        norm = bs.normalize_balance_v2(raw)
        self.assertEqual(norm["net_value"], {"amount": 15888.4, "currency": "USD"})
        self.assertEqual(norm["buying_power"], {"amount": 12788.56, "currency": "USD"})
        self.assertIsNone(norm["margin"])

    def test_merge_positions_preserves_kill_price_and_thesis(self) -> None:
        existing = [
            {
                "ticker": "ANT",
                "contract": "124C 7DTE",
                "qty": 1,
                "kill_price": 120.19,
                "thesis": "AI momentum breakout",
            }
        ]
        live_options = [
            {
                "institution": "Robinhood",
                "units": 2.0,
                "average_purchase_price": 5.50,
                "price": 6.80,
                "open_pnl": 260.0,
                "option": bs.parse_occ_symbol("ANT   261211C00124000"),
            }
        ]
        merged = bs.merge_positions_preserving_rules(existing, live_options)
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["qty"], 2)
        self.assertEqual(merged[0]["kill_price"], 120.19)
        self.assertEqual(merged[0]["thesis"], "AI momentum breakout")
        self.assertEqual(merged[0]["contract"], "124C 12/11")

    def test_partial_failure_retains_working_account(self) -> None:
        class FakeAccountInfo:
            def list_all_user_accounts(self, timeout=None):
                return SimpleNamespace(
                    body={
                        "results": [
                            {"id": "ok-1", "name": "RH Individual", "institution_name": "Robinhood", "kind": "investment", "number": "12345678"},
                            {"id": "bad-2", "name": "Moomoo Margin", "institution_name": "Moomoo", "kind": "investment", "number": "87654321"},
                        ]
                    }
                )

            def get_account_balances_v2(self, account_id=None, timeout=None):
                if account_id == "bad-2":
                    raise RuntimeError("broker maintenance")
                return SimpleNamespace(
                    body={
                        "net_value": {"amount": "12000.00", "currency": "USD"},
                        "cash": [{"amount": "3500.00", "currency": "USD"}],
                        "buying_power": {"amount": "3500.00", "currency": "USD"},
                        "margin": None,
                        "data_freshness": "REALTIME",
                    }
                )

        fake_client = SimpleNamespace(account_information=FakeAccountInfo())
        result = bs.get_live_balances(client=fake_client)
        self.assertTrue(result["partial_failure"])
        self.assertEqual(len(result["accounts"]), 1)
        self.assertEqual(len(result["errors"]), 1)
        self.assertEqual(result["usd_net_total"], 12000.0)
        self.assertEqual(result["usd_buying_power_total"], 3500.0)


if __name__ == "__main__":
    unittest.main()
