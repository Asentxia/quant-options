from __future__ import annotations

import json
import math
import os
import sqlite3
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

import pandas as pd
from fastapi import HTTPException

import ai_router
import alert_daemon
import broker_snaptrade as bs
import causal_moves
import cockpit_server
import engine
import live_check
import live_trigger_watch
import market_calendar
import news_feed
import notifier
import risk_memory
import uw_client

REPO_ROOT = Path(__file__).resolve().parent.parent


def _sample_snapshot() -> dict:
    return {
        "ticker": "SPY",
        "spot": 500.0,
        "health_score": 40,
        "news": {"summary": "[Bearish] Sample headline"},
        "verdict_deterministic": {
            "state": "Invalidated",
            "kill_price": 495.5,
            "why": "Closed below Session VWAP with rising volume.",
            "what_flips_it": "Reclaim 498.00 on 15m close.",
        },
        "tier1": {"session_vwap": 497.0},
        "indicators": {"rsi5": 35.0},
        "guardrail_warnings": [],
    }


class TestAuthorityAndSecurity(unittest.TestCase):
    def test_snaptrade_readonly_proxy_blocks_trading_and_mutations(self) -> None:
        fake_sdk = SimpleNamespace(
            account_information=SimpleNamespace(
                list_all_user_accounts=lambda: "ok_accounts",
                get_account_balances_v2=lambda: "ok_bal",
                some_mutating_call=lambda: "should_block",
            ),
            connections=SimpleNamespace(
                list_brokerage_authorizations=lambda: "ok_conns",
                remove_brokerage_authorization=lambda: "should_block",
            ),
            api_status=SimpleNamespace(check=lambda: "ok_status"),
            trading=SimpleNamespace(place_force_order=lambda **kw: "MUST_NEVER_RUN"),
            authentication=SimpleNamespace(register_snap_trade_user=lambda **kw: "MUST_NEVER_RUN"),
        )
        ro = bs.ReadOnlySnapTradeClient(fake_sdk)
        self.assertEqual(ro.account_information.list_all_user_accounts(), "ok_accounts")
        self.assertEqual(ro.connections.list_brokerage_authorizations(), "ok_conns")
        self.assertEqual(ro.api_status.check(), "ok_status")

        with self.assertRaises(PermissionError):
            _ = ro.trading
        with self.assertRaises(PermissionError):
            _ = ro.authentication
        with self.assertRaises(PermissionError):
            _ = ro.account_information.some_mutating_call
        with self.assertRaises(PermissionError):
            _ = ro.connections.remove_brokerage_authorization

    def test_moomoo_cli_readonly_allowlist_blocks_order_verbs(self) -> None:
        for forbidden in (["place-order"], ["cancel-order", "--id", "1"], ["modify-order"], []):
            with self.assertRaises(PermissionError):
                engine.run_moomoo(forbidden)

        with patch("engine.subprocess.run") as mock_sub:
            mock_sub.return_value = MagicMock(returncode=0, stdout='{"snapshot_list": []}', stderr="")
            out = engine.run_moomoo(["get-security-snapshot", "US.SPY"])
            self.assertEqual(out, {"snapshot_list": []})
            self.assertTrue(mock_sub.called)

    def test_policy_and_skill_files_remove_automated_order_submission(self) -> None:
        for rel in (
            "QUANT_SUITE_SKILL.md",
            "skills/options-and-systematic-trading-suite/SKILL.md",
            ".cursor/rules/quant-skills.mdc",
        ):
            text = (REPO_ROOT / rel).read_text(encoding="utf-8")
            self.assertNotIn("Submit initial limit order", text)
            self.assertNotIn("Submit Limit Order @", text)
            self.assertIn("Human Execution Authority Only", text)

    def test_live_trigger_watch_has_no_hardcoded_live_positions_or_manus_runtime_dep(self) -> None:
        self.assertEqual(live_trigger_watch.BODYGUARD_POSITIONS, [])
        src = (REPO_ROOT / "live_trigger_watch.py").read_text(encoding="utf-8")
        self.assertNotIn("Ask Manus", src)

    def test_desktop_alert_blocks_powershell_command_injection(self) -> None:
        hostile_title = "SPY'; Start-Process calc.exe; # $(whoami)"
        hostile_body = "Body `$(Invoke-Expression bad)` \"quoted\""
        with patch("live_trigger_watch.subprocess.Popen") as mock_popen:
            live_trigger_watch.desktop_alert(hostile_title, hostile_body, urgent=False)
            self.assertTrue(mock_popen.called)
            cmd = mock_popen.call_args[0][0]
            env = mock_popen.call_args[1]["env"]
            ps_script = cmd[-1]
            self.assertNotIn("Start-Process", ps_script)
            self.assertNotIn("Invoke-Expression", ps_script)
            self.assertIn("$env:VIRTUOSO_TOAST_TITLE", ps_script)
            self.assertIn("$env:VIRTUOSO_TOAST_BODY", ps_script)
            self.assertEqual(env["VIRTUOSO_TOAST_TITLE"], hostile_title[:100])


class TestAIRouterAuthority(unittest.TestCase):
    def test_default_router_is_deterministic_with_zero_llm_calls(self) -> None:
        snap = _sample_snapshot()
        with patch("ai_router._try_gemini") as mock_g, patch("ai_router._try_local_ollama") as mock_o:
            out = ai_router.get_smart_verdict(snap)
            mock_g.assert_not_called()
            mock_o.assert_not_called()
        self.assertEqual(out["state"], "Invalidated")
        self.assertEqual(out["kill_price"], 495.5)
        self.assertEqual(out["authority"], "deterministic_engine")

    def test_gemini_cannot_override_deterministic_state_or_kill_price(self) -> None:
        snap = _sample_snapshot()
        fake_resp = MagicMock(
            text=json.dumps(
                {
                    "state": "Intact",
                    "kill_price": 123.45,
                    "news_catalyst_summary": "Calm tape",
                    "why": "Model disagrees with stop.",
                    "what_flips_it": "Break 490",
                }
            )
        )
        fake_client = MagicMock()
        fake_client.models.generate_content.return_value = fake_resp
        fake_google = types.ModuleType("google")
        fake_genai = types.ModuleType("google.genai")
        fake_genai_types = types.ModuleType("google.genai.types")
        fake_genai.Client = MagicMock(return_value=fake_client)
        fake_genai_types.GenerateContentConfig = MagicMock(return_value={})
        fake_genai_types.Tool = MagicMock(return_value={})
        fake_genai_types.GoogleSearch = MagicMock(return_value={})
        fake_genai.types = fake_genai_types
        fake_google.genai = fake_genai

        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-fake-key"}, clear=False), patch.dict(
            sys.modules,
            {"google": fake_google, "google.genai": fake_genai, "google.genai.types": fake_genai_types},
        ):
            out = ai_router.get_smart_verdict(snap, allow_llm=True)

        self.assertEqual(out["state"], "Invalidated")
        self.assertEqual(out["kill_price"], 495.5)
        self.assertEqual(out["_ai_tier"], "Gemini")
        self.assertIsNotNone(out["ai_disagreement"])
        self.assertEqual(out["ai_disagreement"]["proposed_state"], "Intact")
        self.assertEqual(out["ai_disagreement"]["proposed_kill_price"], 123.45)

    def test_ollama_non_finite_or_invalid_schema_rejected_and_falls_back(self) -> None:
        snap = _sample_snapshot()
        bad_resp = MagicMock(status_code=200)
        bad_resp.json.return_value = {"response": '{"state": "Intact", "kill_price": "NaN", "why": "bad"}'}
        with patch.dict(os.environ, {"GEMINI_API_KEY": "", "OLLAMA_MODEL": "test-model"}, clear=False), patch(
            "ai_router.requests.post", return_value=bad_resp
        ):
            out = ai_router.get_smart_verdict(snap, allow_llm=True)
        self.assertEqual(out["_ai_tier"], "Deterministic + Free RSS")
        self.assertEqual(out["state"], "Invalidated")
        self.assertEqual(out["kill_price"], 495.5)


class TestRiskMemoryFailClosed(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._old_db = risk_memory.DB_PATH
        risk_memory.DB_PATH = Path(self._tmp.name) / "diary.db"
        risk_memory._LIVE_EQUITY_CACHE.update({"ts": 0.0, "equity": None, "retrieved_at_utc": None})

    def tearDown(self) -> None:
        risk_memory.DB_PATH = self._old_db
        self._tmp.cleanup()

    def test_no_silent_10000_equity_default(self) -> None:
        with patch("broker_snaptrade.is_configured", return_value=False), patch.dict(os.environ, {}, clear=True):
            status = risk_memory.get_account_equity_status()
            self.assertIsNone(status["equity"])
            self.assertEqual(status["status"], "unknown")
            self.assertFalse(status["verified"])
            self.assertIsNone(risk_memory.get_effective_account_equity())

            sz = risk_memory.calculate_position_size(1.50)
            self.assertFalse(sz["sizing_allowed"])
            self.assertEqual(sz["status"], "DATA_UNAVAILABLE")
            self.assertEqual(sz["recommended_contracts"], 0)
            self.assertEqual(sz["contracts"], 0)

    def test_hypothetical_env_equity_requires_explicit_opt_in(self) -> None:
        with patch("broker_snaptrade.is_configured", return_value=False), patch.dict(
            os.environ, {"ACCOUNT_EQUITY": "10000", "ALLOW_HYPOTHETICAL_EQUITY": "1"}, clear=True
        ):
            sz_live = risk_memory.calculate_position_size(1.50, allow_hypothetical=False)
            self.assertFalse(sz_live["sizing_allowed"])
            self.assertEqual(sz_live["recommended_contracts"], 0)

            sz_hyp = risk_memory.calculate_position_size(1.50, allow_hypothetical=True)
            self.assertTrue(sz_hyp["sizing_allowed"])
            self.assertEqual(sz_hyp["status"], "HYPOTHETICAL")
            self.assertGreater(sz_hyp["recommended_contracts"], 0)

    def test_position_sizing_rejects_nan_inf_and_invalid_bounds(self) -> None:
        for bad_mid in (float("nan"), float("inf"), float("-inf"), 0.0, -1.2):
            res = risk_memory.calculate_position_size(bad_mid, account_equity=10000.0)
            self.assertFalse(res["sizing_allowed"])
            self.assertEqual(res["recommended_contracts"], 0)

        for bad_stop in (float("nan"), 0.0, -10.0, 150.0):
            res = risk_memory.calculate_position_size(1.50, account_equity=10000.0, stop_loss_option_pct=bad_stop)
            self.assertFalse(res["sizing_allowed"])
            self.assertEqual(res["recommended_contracts"], 0)

        res_bad_eq = risk_memory.calculate_position_size(1.50, account_equity=float("nan"))
        self.assertFalse(res_bad_eq["sizing_allowed"])
        self.assertEqual(res_bad_eq["recommended_contracts"], 0)

    def test_tilt_guardrails_fail_closed_on_unknown_equity_and_use_wal_and_et_day(self) -> None:
        risk_memory.log_trade("SPY", "500C", "SELL", 1, 1.0, pnl_usd=-400.0)
        later_utc = datetime.now(timezone.utc) + timedelta(minutes=20)
        with patch("broker_snaptrade.is_configured", return_value=False), patch.dict(os.environ, {}, clear=True):
            tilt = risk_memory.check_tilt_guardrails(now_utc=later_utc)
        self.assertFalse(tilt["trading_allowed"])
        self.assertEqual(tilt["status"], "DATA_UNAVAILABLE")
        self.assertIsNone(tilt["realized_dd_pct"])
        self.assertFalse(tilt["drawdown_check_verified"])
        self.assertFalse(tilt["unrealized_mtm_included"])

        # With verified $10,000 equity, -$400 is -4.0% <= -3.0% -> RISK_BLOCKED
        tilt_verified = risk_memory.check_tilt_guardrails(account_equity=10000.0, now_utc=later_utc)
        self.assertFalse(tilt_verified["trading_allowed"])
        self.assertEqual(tilt_verified["status"], "RISK_BLOCKED")
        self.assertEqual(tilt_verified["realized_dd_pct"], -4.0)

        con = sqlite3.connect(risk_memory.DB_PATH)
        mode = con.execute("PRAGMA journal_mode").fetchone()[0]
        con.close()
        self.assertEqual(mode.lower(), "wal")


class TestMarketCalendarET(unittest.TestCase):
    def test_dst_summer_and_winter_market_hours(self) -> None:
        # Summer EDT: 2026-07-15 09:45 ET == 06:45 Phoenix MST == 13:45 UTC (OPEN)
        summer_open = datetime(2026, 7, 15, 13, 45, tzinfo=timezone.utc)
        self.assertTrue(market_calendar.is_regular_market_hours(summer_open))
        self.assertTrue(alert_daemon.is_market_hours_mst(now_utc=summer_open))

        # Summer EDT: 2026-07-15 16:15 ET == 13:15 Phoenix MST == 20:15 UTC (CLOSED)
        summer_closed = datetime(2026, 7, 15, 20, 15, tzinfo=timezone.utc)
        self.assertFalse(market_calendar.is_regular_market_hours(summer_closed))
        self.assertTrue(market_calendar.is_past_market_close(summer_closed))

        # Winter EST: 2026-01-15 08:45 ET == 06:45 Phoenix MST == 13:45 UTC (CLOSED premarket)
        winter_pre = datetime(2026, 1, 15, 13, 45, tzinfo=timezone.utc)
        self.assertFalse(market_calendar.is_regular_market_hours(winter_pre))

        # Winter EST: 2026-01-15 09:45 ET == 07:45 Phoenix MST == 14:45 UTC (OPEN)
        winter_open = datetime(2026, 1, 15, 14, 45, tzinfo=timezone.utc)
        self.assertTrue(market_calendar.is_regular_market_hours(winter_open))

    def test_holidays_and_early_closes(self) -> None:
        # Good Friday 2026-04-03 (NYSE closed)
        good_friday = datetime(2026, 4, 3, 15, 0, tzinfo=timezone.utc)
        self.assertFalse(market_calendar.is_regular_market_hours(good_friday))

        # Independence Day observed Friday 2026-07-03 (July 4, 2026 is Saturday)
        july3_observed = datetime(2026, 7, 3, 15, 0, tzinfo=timezone.utc)
        self.assertFalse(market_calendar.is_regular_market_hours(july3_observed))

        # Black Friday 2026-11-27 (13:00 EST early close)
        bf_1230_et = datetime(2026, 11, 27, 12, 30, tzinfo=ZoneInfo("America/New_York")).astimezone(timezone.utc)
        bf_1330_et = datetime(2026, 11, 27, 13, 30, tzinfo=ZoneInfo("America/New_York")).astimezone(timezone.utc)
        self.assertTrue(market_calendar.is_regular_market_hours(bf_1230_et))
        self.assertEqual(market_calendar.remaining_session_minutes(bf_1230_et), 30.0)
        pin_active, _ = market_calendar.is_expiry_pin_window(bf_1230_et)
        self.assertTrue(pin_active)
        self.assertFalse(market_calendar.is_regular_market_hours(bf_1330_et))

    def test_macro_windows_anchored_to_et_across_dst(self) -> None:
        # 08:30 EDT in July (05:30 MST) and 08:30 EST in January (06:30 MST)
        july_cpi = datetime(2026, 7, 15, 8, 30, tzinfo=ZoneInfo("America/New_York")).astimezone(timezone.utc)
        jan_cpi = datetime(2026, 1, 15, 8, 30, tzinfo=ZoneInfo("America/New_York")).astimezone(timezone.utc)
        self.assertIn("08:30 ET Macro", market_calendar.active_macro_window(july_cpi) or "")
        self.assertIn("08:30 ET Macro", market_calendar.active_macro_window(jan_cpi) or "")


class TestCockpitAndUI(unittest.TestCase):
    def test_analyze_defaults_to_deterministic_and_redacts_500_errors(self) -> None:
        calls: list[bool] = []

        def spy(s, allow_llm=False):
            calls.append(allow_llm)
            return ai_router.get_smart_verdict(s, allow_llm=False)

        with patch("cockpit_server.analyze_ticker", return_value=_sample_snapshot()), patch(
            "cockpit_server.get_smart_verdict", side_effect=spy
        ):
            cockpit_server.api_analyze(ticker="SPY", contract=None, entry=None, use_gemini=False)
            cockpit_server.api_analyze(ticker="SPY", contract=None, entry=None, use_gemini=True)
        self.assertEqual(calls, [False, True])

        with patch("cockpit_server.analyze_ticker", side_effect=RuntimeError("SECRET_INTERNAL_TOKEN_XYZ")):
            with self.assertRaises(HTTPException) as ctx:
                cockpit_server.api_analyze(ticker="SPY", contract=None, entry=None, use_gemini=False)
        self.assertEqual(ctx.exception.status_code, 500)
        self.assertNotIn("SECRET_INTERNAL_TOKEN_XYZ", str(ctx.exception.detail))

        with self.assertRaises(HTTPException) as ctx_bad:
            cockpit_server.api_analyze(ticker="SPY;rm -rf", contract=None, entry=None, use_gemini=False)
        self.assertEqual(ctx_bad.exception.status_code, 400)

    def test_accounts_endpoint_disabled_by_default(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(HTTPException) as ctx:
                cockpit_server.api_accounts()
        self.assertEqual(ctx.exception.status_code, 403)

    def test_cockpit_html_escapes_untrusted_fields(self) -> None:
        html = (REPO_ROOT / "cockpit.html").read_text(encoding="utf-8")
        self.assertIn("function escapeHtml(", html)
        self.assertIn("${escapeHtml(w)}", html)
        self.assertIn("${escapeHtml(l.name)}", html)
        self.assertNotIn('<div class="warn-item">${w}</div>', html)


class TestBrokerSyncAndDataIntegrity(unittest.TestCase):
    def test_partial_failure_preserves_failed_broker_positions_atomically(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            pf = Path(td) / "positions.json"
            pf.write_text(
                json.dumps(
                    [
                        {"ticker": "SPY", "contract": "500C 12/18", "broker": "Robinhood", "qty": 2, "kill_price": 495.0},
                        {"ticker": "QQQ", "contract": "450P 12/18", "broker": "Schwab", "qty": 1, "kill_price": 455.0},
                    ]
                ),
                encoding="utf-8",
            )
            fake_live = {
                "retrieved_at_utc": "2026-12-07T15:00:00+00:00",
                "total_positions": 1,
                "option_count": 1,
                "positions": [],
                "options": [
                    {
                        "institution": "Robinhood",
                        "units": 2.0,
                        "average_purchase_price": 2.0,
                        "price": 2.5,
                        "open_pnl": 100.0,
                        "option": bs.parse_occ_symbol("SPY   261218C00500000"),
                    }
                ],
                "errors": [{"account_id": "acc2", "institution": "Schwab", "error": "Timeout"}],
                "partial_failure": True,
            }
            with patch("broker_snaptrade.get_live_positions", return_value=fake_live):
                res = bs.sync_positions_file(path=pf, dry_run=False)
            saved = json.loads(pf.read_text(encoding="utf-8"))
        self.assertTrue(res["updated"])
        self.assertEqual(res["preserved_stale_count"], 1)
        by_ticker = {r["ticker"]: r for r in saved}
        self.assertIn("SPY", by_ticker)
        self.assertIn("QQQ", by_ticker)
        self.assertEqual(by_ticker["QQQ"]["sync_status"], "stale_partial_failure")
        self.assertEqual(by_ticker["SPY"]["kill_price"], 495.0)

    def test_uw_client_preserves_missing_fields_and_tags_estimates(self) -> None:
        with patch("uw_client._get_uw_key", return_value="fake-key"), patch(
            "uw_client._uw_get",
            side_effect=[
                {"data": [{"strike": "500", "call_gamma": None, "put_gamma": "500000"}]},
                {"data": [{"net_call_premium": None, "net_put_premium": None}]},
                {"data": []},
                {"data": []},
                {"data": [{"net_call_premium": None, "net_put_premium": "1000"}]},
            ],
        ):
            out = uw_client.fetch_uw_intelligence("SPY", 500.0)
        self.assertTrue(out["is_estimate"])
        self.assertIn("retrieved_at_utc", out)
        self.assertTrue(out["gex"]["put_gamma_sign_normalized"])
        self.assertEqual(out["gex"]["partial_missing_side_rows"], 1)
        self.assertEqual(out["net_premium"]["status"], "DATA_UNAVAILABLE")
        self.assertIsNone(out["net_premium"]["net_call_prem"])
        self.assertEqual(out["market_tide"]["status"], "DATA_UNAVAILABLE")

    def test_notifier_respects_external_egress_kill_switch(self) -> None:
        with patch.dict(
            os.environ,
            {
                "VIRTUOSO_DISABLE_EXTERNAL_ALERTS": "1",
                "NTFY_TOPIC": "some-topic",
                "TELEGRAM_BOT_TOKEN": "tok",
                "TELEGRAM_CHAT_ID": "123",
            },
            clear=True,
        ), patch("notifier.requests.post") as mock_post:
            res = notifier.send_alert("Test", "Body")
        mock_post.assert_not_called()
        self.assertEqual(res, ["console_only"])

    def test_live_check_gcp_is_disabled_by_default_and_has_no_hardcoded_project(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(live_check._gcp_logging_enabled(False))
            st = live_check.log_to_gcp(
                {"timestamp_mst": "x", "ticker": "SPY", "spot": 500.0, "health_score": 80, "tier1": {"session_vwap": 499.0}},
                {"state": "Intact", "kill_price": 495.0, "why": "ok", "what_flips_it": "x"},
                None,
            )
            self.assertEqual(st["firestore"], "disabled_no_project")
            self.assertEqual(st["bigquery"], "disabled_no_project")

    def test_split_closed_and_forming_handles_open_mode_and_nan(self) -> None:
        df = pd.DataFrame(
            [
                {"time": "2026-12-07 09:30:00", "timestamp": 1000.0, "open": 100.0, "high": 101.0, "low": 99.5, "close": 100.5, "volume": 10},
                {"time": "2026-12-07 09:35:00", "timestamp": 1300.0, "open": 100.5, "high": 102.0, "low": 100.0, "close": 101.5, "volume": 12},
                {"time": "2026-12-07 09:40:00", "timestamp": 1600.0, "open": float("nan"), "high": 102.0, "low": 100.0, "close": 101.5, "volume": 12},
            ]
        )
        # At now_ts=1400 in open-timestamp mode with 300s bars: 1000+300=1300<=1400 (closed), 1300+300=1600>1400 (forming!)
        closed, forming = engine.split_closed_and_forming(df, now_ts=1400.0, bar_duration_seconds=300, timestamp_mode="open")
        self.assertEqual(len(closed), 1)
        self.assertEqual(float(closed.iloc[0]["timestamp"]), 1000.0)
        self.assertIsNotNone(forming)
        assert forming is not None
        self.assertEqual(forming["timestamp"], 1300.0)

    def test_live_trigger_watch_news_filter_handles_halted_ticker_without_typeerror(self) -> None:
        state = {"alerts": {}, "seen_whales": []}
        fake_flow = {
            "data": [
                {
                    "ticker": "XYZ",
                    "has_multileg": False,
                    "type": "CALL",
                    "total_premium": 800000,
                    "total_ask_side_prem": 750000,
                    "total_bid_side_prem": 50000,
                    "volume": 5000,
                    "open_interest": 1000,
                    "strike": 50,
                    "expiry": (datetime.now(timezone.utc) + timedelta(days=5)).strftime("%Y-%m-%d"),
                    "has_sweep": True,
                }
            ]
        }
        fake_snap = {"spot": 51.0, "tier1": {"session_vwap": 50.0}, "last_closed_5m": {"close": 51.0}}
        fake_news = {"halt_flag": True, "headlines": [{"title": "XYZ trading halted pending news"}]}
        with patch("live_trigger_watch.uw_client._uw_get", return_value=fake_flow), patch(
            "live_trigger_watch.engine.analyze_ticker", return_value=fake_snap
        ), patch("live_trigger_watch.news_feed.fetch_live_news", return_value=fake_news) as mock_news, patch(
            "live_trigger_watch.fire_alert"
        ) as mock_alert:
            live_trigger_watch.scan_aplus_unusual_whales(state)
        mock_news.assert_called_once_with("XYZ")
        mock_alert.assert_not_called()


if __name__ == "__main__":
    unittest.main()
