from __future__ import annotations

import os
from pathlib import Path
from typing import List

import requests
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env")


def send_alert(title: str, body: str, priority: str = "high", tags: str = "chart_with_upwards_trend") -> List[str]:
    """
    Sends concise alert to:
    1. iPhone via free ntfy.sh app (if NTFY_TOPIC set in .env)
    2. Telegram (if TELEGRAM_BOT_TOKEN & TELEGRAM_CHAT_ID set in .env)
    Always prints cleanly to local console.
    """
    load_dotenv(Path(__file__).resolve().parent / ".env", override=True)
    sent: List[str] = []

    print(f"\n>>> ALERT [{priority.upper()}] {title}\n{body}\n")

    topic = os.getenv("NTFY_TOPIC", "").strip()
    if topic:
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
            print(f"  [ntfy error: {e}]")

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
            print(f"  [telegram error: {e}]")

    return sent


if __name__ == "__main__":
    res = send_alert("Options Copilot Test", "Alerts are connected! You will only get A+ 4-Gate setups & Kill-Price warnings.", priority="default", tags="white_check_mark")
    print("Delivered via:", res)
