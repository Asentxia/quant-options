from __future__ import annotations

import os
import re
from pathlib import Path
from typing import List

import requests
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env", override=False)

_NTFY_TOPIC_RE = re.compile(r"^[A-Za-z0-9._\-]{1,64}$")


def external_alerts_disabled() -> bool:
    return os.getenv("VIRTUOSO_DISABLE_EXTERNAL_ALERTS", "").strip().lower() in ("1", "true", "yes")


def send_alert(title: str, body: str, priority: str = "high", tags: str = "chart_with_upwards_trend") -> List[str]:
    """
    Sends concise alert to configured channels:
    1. ntfy.sh (if NTFY_TOPIC is set and valid; note public ntfy.sh topics are unauthenticated)
    2. Telegram (if TELEGRAM_BOT_TOKEN & TELEGRAM_CHAT_ID are set)
    Always prints cleanly to local console.
    Set VIRTUOSO_DISABLE_EXTERNAL_ALERTS=1 to suppress all external HTTP egress.
    """
    load_dotenv(Path(__file__).resolve().parent / ".env", override=False)
    sent: List[str] = []

    print(f"\n>>> ALERT [{priority.upper()}] {title}\n{body}\n")

    if external_alerts_disabled():
        return ["console_only"]

    topic = os.getenv("NTFY_TOPIC", "").strip()
    if topic and _NTFY_TOPIC_RE.match(topic):
        try:
            safe_title = (
                title.replace("\u2014", "-")
                .replace("\u2013", "-")
                .replace("\u2192", "->")
                .encode("ascii", "ignore")
                .decode("ascii")[:120]
            )
            r = requests.post(
                f"https://ntfy.sh/{topic}",
                data=body.encode("utf-8"),
                headers={
                    "Title": safe_title,
                    "Priority": priority,  # default | high | urgent
                    "Tags": tags,
                },
                timeout=8,
            )
            if r.status_code < 300:
                sent.append(f"ntfy:{topic}")
        except Exception as e:
            print(f"  [ntfy error: {type(e).__name__}]")

    tg_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    tg_chat = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if tg_token and tg_chat:
        try:
            r = requests.post(
                f"https://api.telegram.org/bot{tg_token}/sendMessage",
                json={"chat_id": tg_chat, "text": f"{title}\n\n{body}"},
                timeout=8,
            )
            if r.status_code < 300:
                sent.append("telegram")
        except Exception as e:
            print(f"  [telegram error: {type(e).__name__}]")

    return sent


if __name__ == "__main__":
    res = send_alert(
        "Virtuoso Options Test",
        "Alerts are connected! Advisory research alerts only.",
        priority="default",
        tags="white_check_mark",
    )
    print("Delivered via:", res)
