"""Calendar attributes for dim_date and weekly forecasting features.

The source does not state a country. A US calendar is used because the only two
calendar days without any sales line are 2025-11-27 (US Thanksgiving) and 2025-12-25
(Christmas), which are typical US store-closure days. Every attribute here is a calendar
fact known in advance, so it is safe to use for a forecast target week.
"""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
from pandas.tseries.holiday import USFederalHolidayCalendar

# Retail seasons (US convention). Windows are inclusive.
BACK_TO_SCHOOL = ((8, 1), (9, 7))
HOLIDAY_PEAK = ((11, 24), (12, 31))
STORE_CLOSURE_HOLIDAYS = ("Thanksgiving Day", "Christmas Day")


def _thanksgiving(year: int) -> date:
    nov1 = date(year, 11, 1)
    first_thursday = nov1 + timedelta(days=(3 - nov1.weekday()) % 7)
    return first_thursday + timedelta(weeks=3)


def retail_events(start: date, end: date) -> dict[date, str]:
    """US federal holidays plus key retail event days between start and end."""
    names: dict[date, str] = {}
    cal = USFederalHolidayCalendar()
    hol = cal.holidays(start=start, end=end, return_name=True)
    for ts, name in hol.items():
        label = {"Thanksgiving": "Thanksgiving Day", "Christmas": "Christmas Day"}.get(name, name)
        names[ts.date()] = label
    for year in range(start.year, end.year + 1):
        extra = {
            _thanksgiving(year) + timedelta(days=1): "Black Friday",
            date(year, 12, 24): "Christmas Eve",
            date(year, 12, 31): "New Year's Eve",
        }
        for d, label in extra.items():
            if start <= d <= end:
                names.setdefault(d, label)
    return names


def _in_window(d: date, window: tuple[tuple[int, int], tuple[int, int]]) -> bool:
    (m1, d1), (m2, d2) = window
    return date(d.year, m1, d1) <= d <= date(d.year, m2, d2)


def build_dim_date(
    start: date,
    end: date,
    observed_sales_days: set[date] | None = None,
    coverage_start: date | None = None,
    coverage_end: date | None = None,
) -> pd.DataFrame:
    events = retail_events(start, end)
    rows = []
    for ts in pd.date_range(start, end, freq="D"):
        d = ts.date()
        name = events.get(d)
        in_coverage = (coverage_start is None or d >= coverage_start) and (coverage_end is None or d <= coverage_end)
        rows.append(
            {
                "date_key": int(d.strftime("%Y%m%d")),
                "calendar_date": d,
                "day_of_week": d.isoweekday(),
                "day_name": ts.day_name(),
                "is_weekend": d.isoweekday() >= 6,
                "week_start": d - timedelta(days=d.weekday()),
                "iso_year": d.isocalendar().year,
                "iso_week": d.isocalendar().week,
                "month": d.month,
                "month_name": ts.month_name(),
                "quarter": (d.month - 1) // 3 + 1,
                "year": d.year,
                "year_month": d.strftime("%Y-%m"),
                "holiday_name": name,
                "is_holiday_or_event": name is not None,
                "is_planned_closure": name in STORE_CLOSURE_HOLIDAYS,
                "is_back_to_school": _in_window(d, BACK_TO_SCHOOL),
                "is_holiday_peak": _in_window(d, HOLIDAY_PEAK),
                "has_observed_sales": (d in observed_sales_days)
                if (observed_sales_days is not None and in_coverage)
                else None,
                "is_in_data_coverage": in_coverage,
            }
        )
    return pd.DataFrame(rows)


def weekly_calendar_features(dim_date: pd.DataFrame) -> pd.DataFrame:
    """Aggregate calendar facts to Monday-start weeks (features for a target week)."""
    g = dim_date.groupby("week_start")
    out = pd.DataFrame(
        {
            "week_start": list(g.groups.keys()),
            "n_holiday_or_event_days": g["is_holiday_or_event"].sum().to_numpy(),
            "n_planned_closure_days": g["is_planned_closure"].sum().to_numpy(),
            "back_to_school_days": g["is_back_to_school"].sum().to_numpy(),
            "holiday_peak_days": g["is_holiday_peak"].sum().to_numpy(),
            "week_of_year": g["iso_week"].first().to_numpy(),
            "month_of_week": g["month"].agg(lambda s: s.mode().iloc[0]).to_numpy(),
        }
    )
    out["is_black_friday_week"] = g["holiday_name"].agg(lambda s: (s == "Black Friday").any()).to_numpy()
    out["is_christmas_week"] = (
        g["holiday_name"].agg(lambda s: s.isin(["Christmas Eve", "Christmas Day"]).any()).to_numpy()
    )
    return out
