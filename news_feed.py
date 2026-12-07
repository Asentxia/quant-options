from __future__ import annotations

import email.utils
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any, Dict, List
from urllib.parse import quote_plus
from zoneinfo import ZoneInfo

import requests

TZ_MST = ZoneInfo("America/Phoenix")

BULLISH_KW = [
    "upgrade", "raises price target", "raised price target", "beats", "surge", "soar",
    "partnership", "contract", "joins nasdaq", "join nasdaq", "joins s&p 500", "buyback",
    "approval", "fda approves", "record high", "52-week high", "strong buy", "outperform",
    "rate cut", "eases fed", "rally", "breakout",
]
BEARISH_KW = [
    "downgrade", "cuts price target", "misses", "plunge", "tumble", "crash", "halt",
    "halted", "luld", "sec probe", "investigation", "lawsuit", "offering", "dilution",
    "bankruptcy", "recall", "warning", "cuts guidance", "lowered guidance", "tariff",
    "sell rating", "underperform", "layoffs", "breach", "is down", "falls", "drops",
    "slips", "sinks", "slumps", "sell-off", "selloff",
]
HALT_KW = ["trading halt", "halted", "luld", "circuit breaker", "suspended"]
EARNINGS_KW = ["earnings", "quarterly results", "q1 ", "q2 ", "q3 ", "q4 ", "eps ", "reports results"]


def _fetch_rss(url: str, timeout: int = 6) -> List[Dict[str, Any]]:
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) OptionsCopilot/1.0"}
    items: List[Dict[str, Any]] = []
    try:
        r = requests.get(url, headers=headers, timeout=timeout)
        if r.status_code != 200 or not r.text.strip():
            return []
        root = ET.fromstring(r.text)
        for item in root.findall(".//item")[:8]:
            title = (item.findtext("title") or "").strip()
            pub = (item.findtext("pubDate") or "").strip()
            source = (item.findtext("source") or "").strip()
            age_hours = None
            if pub:
                try:
                    dt = email.utils.parsedate_to_datetime(pub)
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=timezone.utc)
                    age_hours = round((datetime.now(timezone.utc) - dt).total_seconds() / 3600.0, 1)
                except Exception:
                    age_hours = None
            if title:
                items.append({"title": title, "source": source, "age_hours": age_hours})
    except Exception:
        return []
    return items


def fetch_live_news(ticker: str) -> Dict[str, Any]:
    """
    Free, zero-quota News First engine:
    Pulls Yahoo Finance RSS + Google News RSS (ticker + macro), scores catalyst freshness (<24h = <1 session),
    flags halts/earnings/macro windows, and enforces the Fresh Bullish Catalyst Rule.
    """
    t = ticker.upper().split(".")[-1]
    yahoo_url = f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={quote_plus(t)}&region=US&lang=en-US"
    gnews_url = f"https://news.google.com/rss/search?q={quote_plus('\"' + t + '\" stock OR shares when:2d')}&hl=en-US&gl=US&ceid=US:en"
    macro_url = "https://news.google.com/rss/search?q=US+stock+market+Fed+CPI+payrolls+when:1d&hl=en-US&gl=US&ceid=US:en"

    ticker_items = _fetch_rss(yahoo_url) + _fetch_rss(gnews_url)
    macro_items = _fetch_rss(macro_url)[:3]

    # Deduplicate by normalized title prefix
    seen = set()
    deduped: List[Dict[str, Any]] = []
    for it in ticker_items:
        key = re.sub(r"[^a-z0-9]", "", it["title"].lower())[:45]
        if key not in seen:
            seen.add(key)
            deduped.append(it)

    # Sort freshest first
    deduped.sort(key=lambda x: x["age_hours"] if x["age_hours"] is not None else 999.0)
    top = deduped[:5]

    bull_hits = 0
    bear_hits = 0
    halt_flag = False
    earnings_flag = False
    fresh_bullish_catalyst = False
    fresh_bearish_catalyst = False

    for it in top:
        tl = it["title"].lower()
        is_fresh = it["age_hours"] is not None and it["age_hours"] <= 24.0
        b_hit = any(k in tl for k in BULLISH_KW)
        s_hit = any(k in tl for k in BEARISH_KW)
        if any(k in tl for k in HALT_KW):
            halt_flag = True
        if any(k in tl for k in EARNINGS_KW) and is_fresh:
            earnings_flag = True
        if b_hit:
            bull_hits += 1
            if is_fresh:
                fresh_bullish_catalyst = True
        if s_hit:
            bear_hits += 1
            if is_fresh:
                fresh_bearish_catalyst = True

    sentiment = "Neutral"
    if bull_hits > bear_hits:
        sentiment = "Bullish"
    elif bear_hits > bull_hits:
        sentiment = "Bearish"
    elif bull_hits > 0 and bear_hits > 0:
        sentiment = "Mixed"

    # Macro time-window check (MST: 6:30 CPI/NFP, 8:00 ISM/UMich, 12:00/12:30 FOMC)
    now_mst = datetime.now(TZ_MST)
    hm = now_mst.hour * 60 + now_mst.minute
    macro_window = None
    for label, target_m in [("6:30 MST Macro (CPI/NFP)", 6 * 60 + 30), ("8:00 MST Data (ISM/Sent)", 8 * 60), ("12:00 MST FOMC", 12 * 60), ("12:30 MST Powell", 12 * 60 + 30)]:
        if abs(hm - target_m) <= 15:
            macro_window = f"BLOCK WINDOW: Within 15m of {label}"

    top_headline = top[0]["title"] if top else "No breaking ticker headlines found."
    top_age = f" ({top[0]['age_hours']}h ago)" if (top and top[0]["age_hours"] is not None) else ""
    macro_headline = macro_items[0]["title"] if macro_items else ""

    summary = f"[{sentiment}] {top_headline}{top_age}"
    if fresh_bullish_catalyst and sentiment == "Bullish":
        summary = f"[FRESH BULL CATALYST <1d] {top_headline}{top_age}"
    elif halt_flag:
        summary = f"[HALT ALERT] {top_headline}{top_age}"

    return {
        "source": "Free Live RSS (Yahoo + Google News)",
        "sentiment": sentiment,
        "fresh_bullish_catalyst": fresh_bullish_catalyst,
        "fresh_bearish_catalyst": fresh_bearish_catalyst,
        "halt_flag": halt_flag,
        "earnings_flag": earnings_flag,
        "macro_window": macro_window,
        "summary": summary,
        "macro_headline": macro_headline,
        "headlines": top,
    }


if __name__ == "__main__":
    import json, sys
    sym = sys.argv[1] if len(sys.argv) > 1 else "SPY"
    print(json.dumps(fetch_live_news(sym), indent=2))
