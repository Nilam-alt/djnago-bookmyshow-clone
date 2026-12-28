"""Admin dashboard. All totals are aggregated inside the database."""
import csv
from datetime import datetime, time, timedelta

from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import permission_required
from django.contrib.auth.models import User
from django.db.models import Count, Q, Sum
from django.db.models.functions import ExtractHour, TruncDate, TruncMonth, TruncWeek, TruncYear
from django.http import StreamingHttpResponse
from django.shortcuts import render
from django.utils import timezone
from django.utils.dateparse import parse_date

from .models import Booking, Payment, Seat

PERIODS = {"daily": TruncDate, "weekly": TruncWeek, "monthly": TruncMonth, "yearly": TruncYear}


def date_range(request):
    today = timezone.localdate()

    def read(key, default):
        try:
            return parse_date(request.GET.get(key, "")) or default
        except ValueError:
            return default

    start, end = sorted([read("start", today - timedelta(days=30)), read("end", today)])
    bounds = (timezone.make_aware(datetime.combine(start, time.min)),
              timezone.make_aware(datetime.combine(end + timedelta(days=1), time.min)))
    return start, end, bounds


@staff_member_required
@permission_required("movies.view_dashboard", raise_exception=True)
def dashboard(request):
    start, end, (since, until) = date_range(request)
    period = request.GET.get("period") if request.GET.get("period") in PERIODS else "daily"
    in_range = Booking.objects.filter(booked_at__gte=since, booked_at__lt=until)
    sold = in_range.filter(status="confirmed")

    totals = in_range.aggregate(
        confirmed=Count("id", filter=Q(status="confirmed")),
        cancelled=Count("id", filter=Q(status__in=["cancelled", "expired"])),
        revenue=Sum("amount", filter=Q(status="confirmed")))
    refunds = Payment.objects.filter(
        status="refunded", created_at__gte=since, created_at__lt=until
    ).aggregate(count=Count("id"), amount=Sum("amount"))

    trend = (sold.annotate(period=PERIODS[period]("booked_at")).values("period")
             .annotate(bookings=Count("id"), revenue=Sum("amount")).order_by("period"))
    movies = (sold.values("movie__name").annotate(bookings=Count("id"), revenue=Sum("amount"))
              .order_by("-bookings")[:5])
    theaters = (sold.values("theater__name").annotate(bookings=Count("id"), revenue=Sum("amount"))
                .order_by("-revenue")[:5])
    hours = (sold.annotate(hour=ExtractHour("booked_at")).values("hour")
             .annotate(bookings=Count("id")).order_by("-bookings")[:5])
    occupancy = (Seat.objects.filter(theater__time__gte=since, theater__time__lt=until)
                 .values("theater__name")
                 .annotate(seats=Count("id"), booked=Count("id", filter=Q(is_booked=True)))
                 .order_by("theater__name"))
    users = (User.objects.filter(date_joined__gte=since, date_joined__lt=until)
             .annotate(day=TruncDate("date_joined")).values("day")
             .annotate(total=Count("id")).order_by("day"))

    tables = [
        (f"{period.title()} revenue and booking trend", ["Period", "Bookings", "Revenue"],
         [[r["period"].strftime("%d %b %Y"), r["bookings"], r["revenue"]] for r in trend]),
        ("Most booked movies", ["Movie", "Bookings", "Revenue"],
         [[r["movie__name"], r["bookings"], r["revenue"]] for r in movies]),
        ("Top theaters", ["Theater", "Bookings", "Revenue"],
         [[r["theater__name"], r["bookings"], r["revenue"]] for r in theaters]),
        ("Occupancy (shows in range)", ["Theater", "Booked", "Seats", "Occupancy"],
         [[r["theater__name"], r["booked"], r["seats"],
           f'{r["booked"] * 100 / r["seats"]:.1f}%'] for r in occupancy]),
        ("Peak booking hours", ["Hour", "Bookings"],
         [[f'{r["hour"]:02d}:00', r["bookings"]] for r in hours]),
        ("User growth", ["Date", "New users"],
         [[r["day"].strftime("%d %b %Y"), r["total"]] for r in users]),
    ]

    today = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    starts = [("Today", today), ("This week", today - timedelta(days=today.weekday())),
              ("This month", today.replace(day=1)), ("This year", today.replace(month=1, day=1))]
    summary = Booking.objects.filter(status="confirmed").aggregate(**{
        f"r{i}": Sum("amount", filter=Q(booked_at__gte=when)) for i, (_, when) in enumerate(starts)})

    return render(request, "movies/dashboard.html", {
        "start": start, "end": end, "period": period, "periods": list(PERIODS),
        "cards": [(label, f'₹{summary[f"r{i}"] or 0}') for i, (label, _) in enumerate(starts)] + [
            ("Revenue in range", f'₹{totals["revenue"] or 0}'),
            ("Confirmed bookings", totals["confirmed"]),
            ("Cancelled or expired", totals["cancelled"]),
            ("Refunds", f'{refunds["count"]} (₹{refunds["amount"] or 0})'),
        ],
        "tables": tables,
    })


class Echo:
    def write(self, value):
        return value


def safe(value):
    """Stop spreadsheets treating text as a formula."""
    text = str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@") else text


@staff_member_required
@permission_required("movies.view_dashboard", raise_exception=True)
def export_csv(request):
    start, end, (since, until) = date_range(request)
    rows = (Booking.objects.filter(booked_at__gte=since, booked_at__lt=until)
            .values_list("id", "user__username", "movie__name", "theater__name",
                         "seat__seat_number", "status", "amount", "booked_at")
            .order_by("id"))
    writer = csv.writer(Echo())

    def stream():
        yield writer.writerow(["Booking", "User", "Movie", "Theater", "Seat",
                               "Status", "Amount", "Booked at"])
        for row in rows.iterator(chunk_size=2000):
            when = timezone.localtime(row[-1]).strftime("%Y-%m-%d %H:%M")
            yield writer.writerow([safe(v) for v in row[:-1]] + [when])

    response = StreamingHttpResponse(stream(), content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="bookings_{start}_{end}.csv"'
    return response
