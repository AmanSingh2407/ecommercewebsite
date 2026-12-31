"""Reporting windows use local calendar days and half-open timestamps."""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from rest_framework.exceptions import ValidationError

TZ = ZoneInfo("Asia/Kolkata")
DAY = timedelta(days=1)
PRESETS = ("today", "yesterday", "last_7_days", "last_30_days", "this_week",
           "this_month", "last_month", "this_year", "custom")
INTERVALS = {"daily": "day", "weekly": "week", "monthly": "month", "yearly": "year"}


# Windows
def windows(params, now):
    today = now.astimezone(TZ).date()
    month = today.replace(day=1)
    last = (month - DAY).replace(day=1)
    period = params["period"]
    end = today
    if period == "custom":
        start, end = params["date_from"], params["date_to"]
    elif period == "yesterday":
        start = end = today - DAY
    elif period == "last_month":
        start, end = last, month - DAY
    else:
        start = {"today": today, "last_7_days": today - 6 * DAY, "last_30_days": today - 29 * DAY,
                 "this_week": today - today.weekday() * DAY, "this_month": month,
                 "this_year": month.replace(month=1)}[period]
    days = (end - start).days + 1
    if start.year < 3 or end > today or not 1 <= days <= settings.VENDOR_ANALYTICS_MAX_DAYS:
        raise ValidationError("Invalid reporting dates.")
    prior = start - days * DAY
    if period == "this_week":
        prior = start - 7 * DAY
    elif period in ("this_month", "last_month"):
        prior = (start - DAY).replace(day=1)
    elif period == "this_year":
        prior = start.replace(year=start.year - 1)
    begin = datetime.combine(start, time.min, TZ)
    stop = min(datetime.combine(end + DAY, time.min, TZ), now.astimezone(TZ))
    previous = datetime.combine(prior, time.min, TZ)
    until = begin if period == "last_month" else min(begin, previous + (stop - begin))
    return (begin, stop), (previous, until)


# Bounds
def bounds(field, window):
    return {field + "__gte": window[0], field + "__lt": window[1]}


# Buckets
def buckets(window, interval):
    start, stop = window
    day = start.date()
    while day < stop.date() or (day == stop.date() and stop.time() != time.min):
        if interval == "daily":
            key, following = day, day + DAY
        elif interval == "weekly":
            key = day - day.weekday() * DAY
            following = key + 7 * DAY
        elif interval == "monthly":
            key = day.replace(day=1)
            following = (key + 32 * DAY).replace(day=1)
        else:
            key = day.replace(month=1, day=1)
            following = key.replace(year=key.year + 1)
        yield key, datetime.combine(day, time.min, TZ), min(stop, datetime.combine(following, time.min, TZ))
        day = following
