"""Deterministic US equity/options exchange calendar anchored to America/New_York.

Rules:
- All internal timestamps are UTC.
- Product trading hours, holidays, early closes (13:00 ET), lunch lull, expiry pin
  windows, and US macro release schedules are anchored to America/New_York (ET),
  automatically handling EST/EDT DST transitions.
- Display timestamps convert explicitly to America/Phoenix (MST, UTC-7, no DST).
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Optional, Tuple
from zoneinfo import ZoneInfo

TZ_UTC = timezone.utc
TZ_ET = ZoneInfo("America/New_York")
TZ_PHX = ZoneInfo("America/Phoenix")

REGULAR_OPEN_ET = time(9, 30)
REGULAR_CLOSE_ET = time(16, 0)
EARLY_CLOSE_ET = time(13, 0)

# Scheduled US macro releases anchored to America/New_York (hour, minute, label)
MACRO_WINDOWS_ET = (
    (8, 30, "08:30 ET Macro (CPI/NFP/GDP)"),
    (10, 0, "10:00 ET Macro (ISM/Consumer Sent/JOLTS)"),
    (14, 0, "14:00 ET FOMC Rate Decision / Minutes"),
    (14, 30, "14:30 ET Fed Chair Press Conference"),
)


def _ensure_utc(dt: Optional[datetime] = None) -> datetime:
    if dt is None:
        return datetime.now(TZ_UTC)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=TZ_UTC)
    return dt.astimezone(TZ_UTC)


def _observed_fixed_holiday(year: int, month: int, day: int) -> date:
    d = date(year, month, day)
    if d.weekday() == 5:  # Saturday -> observed Friday
        return d - timedelta(days=1)
    if d.weekday() == 6:  # Sunday -> observed Monday
        return d + timedelta(days=1)
    return d


def _nth_weekday_of_month(year: int, month: int, weekday: int, n: int) -> date:
    first = date(year, month, 1)
    delta = (weekday - first.weekday()) % 7
    return first + timedelta(days=delta + (n - 1) * 7)


def _last_weekday_of_month(year: int, month: int, weekday: int) -> date:
    if month == 12:
        nxt = date(year + 1, 1, 1)
    else:
        nxt = date(year, month + 1, 1)
    last = nxt - timedelta(days=1)
    delta = (last.weekday() - weekday) % 7
    return last - timedelta(days=delta)


def _easter_sunday(year: int) -> date:
    """Anonymous Gregorian Easter algorithm."""
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return date(year, month, day)


def nyse_holidays_for_year(year: int) -> set[date]:
    """Return standard NYSE/US options market full-day holidays for a calendar year."""
    holidays = {
        _observed_fixed_holiday(year, 1, 1),          # New Year's Day
        _nth_weekday_of_month(year, 1, 0, 3),         # MLK Jr. Day (3rd Mon Jan)
        _nth_weekday_of_month(year, 2, 0, 3),         # Washington's Birthday (3rd Mon Feb)
        _easter_sunday(year) - timedelta(days=2),     # Good Friday
        _last_weekday_of_month(year, 5, 0),           # Memorial Day (last Mon May)
        _observed_fixed_holiday(year, 7, 4),          # Independence Day
        _nth_weekday_of_month(year, 9, 0, 1),         # Labor Day (1st Mon Sep)
        _nth_weekday_of_month(year, 11, 3, 4),        # Thanksgiving (4th Thu Nov)
        _observed_fixed_holiday(year, 12, 25),        # Christmas Day
    }
    if year >= 2022:
        holidays.add(_observed_fixed_holiday(year, 6, 19))  # Juneteenth
    # Next year's New Year's Day may be observed on Dec 31 of `year` when Jan 1 is Saturday
    next_ny = _observed_fixed_holiday(year + 1, 1, 1)
    if next_ny.year == year:
        holidays.add(next_ny)
    return holidays


def nyse_early_closes_for_year(year: int) -> set[date]:
    """Return standard NYSE 13:00 ET early-close dates for a calendar year."""
    holidays = nyse_holidays_for_year(year)
    early: set[date] = set()
    # Day after Thanksgiving (Black Friday)
    thanksgiving = _nth_weekday_of_month(year, 11, 3, 4)
    early.add(thanksgiving + timedelta(days=1))
    # Day before Independence Day (July 3 if weekday and not a holiday)
    july3 = date(year, 7, 3)
    if july3.weekday() < 5 and july3 not in holidays:
        early.add(july3)
    # Christmas Eve (Dec 24 if weekday and not a holiday)
    dec24 = date(year, 12, 24)
    if dec24.weekday() < 5 and dec24 not in holidays:
        early.add(dec24)
    return early


def session_bounds_et(
    dt_utc: Optional[datetime] = None,
) -> Tuple[bool, Optional[datetime], Optional[datetime], bool]:
    """Return (is_trading_day, open_et, close_et, is_early_close) for the ET date of dt_utc."""
    now_et = _ensure_utc(dt_utc).astimezone(TZ_ET)
    d = now_et.date()
    if d.weekday() >= 5 or d in nyse_holidays_for_year(d.year):
        return False, None, None, False
    is_early = d in nyse_early_closes_for_year(d.year)
    open_et = datetime.combine(d, REGULAR_OPEN_ET, tzinfo=TZ_ET)
    close_et = datetime.combine(d, EARLY_CLOSE_ET if is_early else REGULAR_CLOSE_ET, tzinfo=TZ_ET)
    return True, open_et, close_et, is_early


def trading_day_et(dt_utc: Optional[datetime] = None) -> str:
    """Return the exchange calendar date string (YYYY-MM-DD) in America/New_York."""
    return _ensure_utc(dt_utc).astimezone(TZ_ET).strftime("%Y-%m-%d")


def format_phoenix_time(dt_utc: Optional[datetime] = None, include_date: bool = True) -> str:
    """Format a UTC datetime in America/Phoenix display time (MST, UTC-7)."""
    phx = _ensure_utc(dt_utc).astimezone(TZ_PHX)
    if include_date:
        return phx.strftime("%Y-%m-%d %H:%M:%S MST")
    return phx.strftime("%H:%M MST")


def is_regular_market_hours(
    dt_utc: Optional[datetime] = None,
    grace_minutes_after_close: int = 5,
) -> bool:
    """Return True during US regular options trading hours in America/New_York."""
    now_et = _ensure_utc(dt_utc).astimezone(TZ_ET)
    is_open_day, open_et, close_et, _ = session_bounds_et(now_et)
    if not is_open_day or open_et is None or close_et is None:
        return False
    end_et = close_et + timedelta(minutes=max(0, grace_minutes_after_close))
    return open_et <= now_et <= end_et


def is_past_market_close(
    dt_utc: Optional[datetime] = None,
    grace_minutes_after_close: int = 5,
) -> bool:
    """Return True once the US session close (+ optional grace) has passed in America/New_York."""
    now_et = _ensure_utc(dt_utc).astimezone(TZ_ET)
    is_open_day, _, close_et, _ = session_bounds_et(now_et)
    if not is_open_day or close_et is None:
        return True
    return now_et >= (close_et + timedelta(minutes=max(0, grace_minutes_after_close)))


def remaining_session_minutes(dt_utc: Optional[datetime] = None) -> float:
    """Return remaining regular-session minutes until actual ET close (early-close aware)."""
    now_et = _ensure_utc(dt_utc).astimezone(TZ_ET)
    is_open_day, _, close_et, _ = session_bounds_et(now_et)
    if not is_open_day or close_et is None:
        return 0.0
    return max(0.0, (close_et - now_et).total_seconds() / 60.0)


def total_session_minutes(dt_utc: Optional[datetime] = None) -> float:
    """Return total regular-session length in minutes (390 regular, 210 early close)."""
    is_open_day, open_et, close_et, _ = session_bounds_et(dt_utc)
    if not is_open_day or open_et is None or close_et is None:
        return 390.0
    return (close_et - open_et).total_seconds() / 60.0


def is_lunch_lull_et(dt_utc: Optional[datetime] = None) -> Tuple[bool, str]:
    """Return (active, label) for NY lunch lull (11:30-13:30 ET; truncated on early closes)."""
    now_et = _ensure_utc(dt_utc).astimezone(TZ_ET)
    is_open_day, _, close_et, is_early = session_bounds_et(now_et)
    if not is_open_day or close_et is None:
        return False, ""
    start_et = datetime.combine(now_et.date(), time(11, 30), tzinfo=TZ_ET)
    end_et = min(datetime.combine(now_et.date(), time(13, 30), tzinfo=TZ_ET), close_et)
    if is_early:
        # On 13:00 ET early-close sessions, 12:00-13:00 ET is the final expiry hour, not a lunch lull.
        end_et = min(end_et, close_et - timedelta(hours=1))
    if start_et <= now_et <= end_et:
        phx_start = start_et.astimezone(TZ_PHX).strftime("%H:%M")
        phx_end = end_et.astimezone(TZ_PHX).strftime("%H:%M")
        return True, f"{start_et.strftime('%H:%M')}-{end_et.strftime('%H:%M')} ET ({phx_start}-{phx_end} MST)"
    return False, ""


def is_expiry_pin_window(dt_utc: Optional[datetime] = None, window_minutes: int = 60) -> Tuple[bool, str]:
    """Return (active, label) during the final hour before actual ET close (early-close aware)."""
    now_et = _ensure_utc(dt_utc).astimezone(TZ_ET)
    is_open_day, _, close_et, is_early = session_bounds_et(now_et)
    if not is_open_day or close_et is None:
        return False, ""
    pin_start_et = close_et - timedelta(minutes=window_minutes)
    if pin_start_et <= now_et <= close_et:
        phx_start = pin_start_et.astimezone(TZ_PHX).strftime("%H:%M")
        tag = "early close" if is_early else "regular close"
        return True, f"After {pin_start_et.strftime('%H:%M')} ET / {phx_start} MST ({tag})"
    return False, ""


def active_macro_window(dt_utc: Optional[datetime] = None, half_window_minutes: int = 15) -> Optional[str]:
    """Return warning message if within +/- half_window_minutes of a scheduled ET macro release."""
    now_et = _ensure_utc(dt_utc).astimezone(TZ_ET)
    is_open_day, _, _, _ = session_bounds_et(now_et)
    if not is_open_day:
        return None
    hm = now_et.hour * 60 + now_et.minute
    for hour_et, min_et, label in MACRO_WINDOWS_ET:
        target_m = hour_et * 60 + min_et
        if abs(hm - target_m) <= half_window_minutes:
            event_et = datetime.combine(now_et.date(), time(hour_et, min_et), tzinfo=TZ_ET)
            phx_str = event_et.astimezone(TZ_PHX).strftime("%H:%M MST")
            return f"BLOCK WINDOW: Within {half_window_minutes}m of {label} ({phx_str})"
    return None


def utc_to_phoenix_chart_ts(epoch_seconds: float) -> int:
    """Convert a UTC Unix epoch to a Phoenix-local display Unix timestamp for Lightweight Charts."""
    dt_phx = datetime.fromtimestamp(float(epoch_seconds), tz=TZ_UTC).astimezone(TZ_PHX)
    offset = dt_phx.utcoffset() or timedelta(0)
    return int(round(float(epoch_seconds) + offset.total_seconds()))
