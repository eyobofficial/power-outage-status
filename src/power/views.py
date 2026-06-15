import calendar
from collections import defaultdict
from datetime import date, datetime, timedelta

from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone
from waffle.decorators import waffle_flag

from .models import PowerOutageEvent, PowerStatus


def health_check(request):
    """Liveness probe for remote monitoring.

    Returns 200 only when power is on. If power is off (or the status is
    unknown) it returns 503 so the remote monitor flags the outage.
    """
    try:
        power_is_on = PowerStatus.objects.get(id=1).is_on
    except PowerStatus.DoesNotExist:
        power_is_on = None

    if power_is_on:
        return JsonResponse({"status": "ok", "power": "on"})

    power = "off" if power_is_on is False else "unknown"
    return JsonResponse({"status": "down", "power": power}, status=503)


def home(request):
    """Display the current power status on the home page."""
    try:
        power_status = PowerStatus.objects.get(id=1)

        local_timestamp = timezone.localtime(power_status.last_updated)
        formatted_timestamp = local_timestamp.strftime("%H:%M %b %d, %Y")

        context = {
            "power_status": power_status,
            "formatted_timestamp": formatted_timestamp,
            "status_text": "ON" if power_status.is_on else "OFF",
            "status_emoji": "🟢" if power_status.is_on else "🔴",
        }

    except PowerStatus.DoesNotExist:
        context = {
            "power_status": None,
            "formatted_timestamp": "Never",
            "status_text": "UNKNOWN",
            "status_emoji": "⚪",
        }

    return render(request, "power/home.html", context)


def _get_month_bounds(year, month):
    """Return timezone-aware start/end datetimes for a given month."""
    tz = timezone.get_current_timezone()
    start = timezone.make_aware(datetime(year, month, 1), tz)
    last_day = calendar.monthrange(year, month)[1]
    end = timezone.make_aware(
        datetime(year, month, last_day, 23, 59, 59, 999999), tz
    )
    return start, end


def _parse_month_param(request):
    """Parse ?month=YYYY-MM from the request, default to current month."""
    now = timezone.localtime(timezone.now())
    param = request.GET.get("month", "")
    try:
        parts = param.split("-")
        year, month = int(parts[0]), int(parts[1])
        if not (1 <= month <= 12 and 1900 <= year <= 2100):
            raise ValueError
    except (ValueError, IndexError):
        year, month = now.year, now.month
    return year, month


def _prev_next_months(year, month):
    if month == 1:
        prev_year, prev_month = year - 1, 12
    else:
        prev_year, prev_month = year, month - 1
    if month == 12:
        next_year, next_month = year + 1, 1
    else:
        next_year, next_month = year, month + 1
    return (
        f"{prev_year}-{prev_month:02d}",
        f"{next_year}-{next_month:02d}",
    )


def _events_for_month(year, month):
    """Return outage events overlapping a given month."""
    start, end = _get_month_bounds(year, month)
    return PowerOutageEvent.objects.filter(
        started_at__lte=end
    ).exclude(
        ended_at__isnull=False, ended_at__lt=start
    ).order_by("started_at")


def _build_calendar_weeks(year, month, events):
    """Build a list-of-weeks structure for the template calendar grid."""
    tz = timezone.get_current_timezone()
    cal = calendar.Calendar(firstweekday=0)

    outages_by_day = defaultdict(list)
    for event in events:
        local_start = timezone.localtime(event.started_at, tz)
        local_end = timezone.localtime(event.ended_at, tz) if event.ended_at else None

        start_date = local_start.date()
        end_date = local_end.date() if local_end else timezone.localtime(timezone.now(), tz).date()

        day = max(start_date, date(year, month, 1))
        last_day = calendar.monthrange(year, month)[1]
        limit = min(end_date, date(year, month, last_day))

        while day <= limit:
            outages_by_day[day.day].append({
                "start": local_start.strftime("%H:%M") if day == start_date else "00:00",
                "end": (
                    local_end.strftime("%H:%M") if local_end and day == end_date else
                    ("now" if event.is_ongoing and day == end_date else "24:00")
                ),
                "ongoing": event.is_ongoing,
            })
            day += timedelta(days=1)

    weeks = []
    for week_dates in cal.monthdayscalendar(year, month):
        week = []
        for day_num in week_dates:
            if day_num == 0:
                week.append(None)
            else:
                week.append({
                    "day": day_num,
                    "outages": outages_by_day.get(day_num, []),
                    "has_outage": day_num in outages_by_day,
                })
        weeks.append(week)
    return weeks


def _format_duration(td):
    total_seconds = int(td.total_seconds())
    hours, remainder = divmod(total_seconds, 3600)
    minutes, _ = divmod(remainder, 60)
    if hours > 0:
        return f"{hours}h {minutes}m"
    return f"{minutes}m"


def _available_months():
    """Return a list of {year, month, label, value} for months that have data."""
    from django.db.models.functions import TruncMonth
    tz = timezone.get_current_timezone()
    months_qs = (
        PowerOutageEvent.objects
        .annotate(m=TruncMonth("started_at"))
        .values_list("m", flat=True)
        .distinct()
        .order_by("-m")
    )
    result = []
    seen = set()
    for dt in months_qs:
        local = timezone.localtime(dt, tz)
        key = (local.year, local.month)
        if key not in seen:
            seen.add(key)
            result.append({
                "year": local.year,
                "month": local.month,
                "label": f"{calendar.month_abbr[local.month]} {local.year}",
                "value": f"{local.year}-{local.month:02d}",
            })
    return result


@waffle_flag("power_outage_calendar_v2")
def outage_history(request):
    """Combined calendar + statistics view for a given month."""
    year, month = _parse_month_param(request)
    events = _events_for_month(year, month)
    event_list = list(events)

    month_label = calendar.month_name[month]
    prev_month, next_month = _prev_next_months(year, month)
    weeks = _build_calendar_weeks(year, month, event_list)

    total_outages = len(event_list)
    durations = [e.duration for e in event_list]
    total_seconds = sum((d.total_seconds() for d in durations), 0.0)
    total_hours = total_seconds / 3600
    avg_duration = timedelta(seconds=total_seconds / total_outages) if total_outages else timedelta()

    longest_event = max(event_list, key=lambda e: e.duration, default=None)
    last_event = events.order_by("-started_at").first()
    ongoing_event = events.filter(ended_at__isnull=True).first()

    tz = timezone.get_current_timezone()

    hour_hours = [0.0] * 24
    dow_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    dow_hours = [0.0] * 7

    for event in event_list:
        local_start = timezone.localtime(event.started_at, tz)
        local_end = timezone.localtime(event.ended_at, tz) if event.ended_at else timezone.localtime(timezone.now(), tz)

        cursor = local_start
        while cursor < local_end:
            h = cursor.hour
            next_hour = cursor.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
            slot_end = min(next_hour, local_end)
            slot_hours = (slot_end - cursor).total_seconds() / 3600
            hour_hours[h] += slot_hours
            dow_hours[cursor.weekday()] += slot_hours
            cursor = slot_end

    max_hour_val = max(hour_hours) if any(hour_hours) else 1
    hour_chart = [
        {
            "label": f"{h:02d}",
            "hours": round(v, 1),
            "pct": round(v / max_hour_val * 100) if max_hour_val else 0,
        }
        for h, v in enumerate(hour_hours)
    ]

    max_dow_val = max(dow_hours) if any(dow_hours) else 1
    dow_chart = [
        {
            "label": dow_names[i],
            "hours": round(v, 1),
            "pct": round(v / max_dow_val * 100) if max_dow_val else 0,
        }
        for i, v in enumerate(dow_hours)
    ]

    context = {
        "year": year,
        "month": month,
        "current_month_value": f"{year}-{month:02d}",
        "month_label": month_label,
        "prev_month": prev_month,
        "next_month": next_month,
        "available_months": _available_months(),
        "weeks": weeks,
        "day_names": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
        "total_outages": total_outages,
        "total_hours": round(total_hours, 1),
        "avg_duration": _format_duration(avg_duration),
        "longest_event": longest_event,
        "longest_duration": _format_duration(longest_event.duration) if longest_event else None,
        "last_event": last_event,
        "ongoing_event": ongoing_event,
        "hour_chart": hour_chart,
        "dow_chart": dow_chart,
    }
    return render(request, "power/history.html", context)
