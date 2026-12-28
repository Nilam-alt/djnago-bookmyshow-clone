"""Seeds 100,000 bookings and times a dashboard query with and without indexes."""
import random
import statistics
import time
from datetime import timedelta

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.db.models import Count, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone

from movies.models import Booking, Movie, Seat, Theater


class Command(BaseCommand):
    def handle(self, *args, **options):
        if not connection.settings_dict["NAME"].endswith("_perf"):
            raise CommandError("Run this only on a database whose name ends with _perf.")
        if Booking.objects.count() < 100000:
            self.seed()
        indexes = Booking._meta.indexes
        with connection.schema_editor() as editor:
            for index in indexes:
                editor.remove_index(Booking, index)
        try:
            before = self.measure()
        finally:
            with connection.schema_editor() as editor:
                for index in indexes:
                    editor.add_index(Booking, index)
        after = self.measure()
        self.stdout.write(f"Bookings: {Booking.objects.count()}")
        for days in before:
            self.stdout.write(f"Daily revenue, last {days} days: {before[days]:.1f} ms without "
                              f"indexes, {after[days]:.1f} ms with indexes")

    def seed(self):
        user, _ = User.objects.get_or_create(username="perf")
        movie, _ = Movie.objects.get_or_create(name="Perf", defaults={"cast": "x", "image": "movies/x.png"})
        now = timezone.now()
        field = Booking._meta.get_field("booked_at")
        field.auto_now_add = False
        for batch in range(20):
            shows = Theater.objects.bulk_create(
                [Theater(name="Perf", movie=movie, time=now) for _ in range(100)])
            seats = Seat.objects.bulk_create(
                [Seat(theater=s, seat_number=str(n), is_booked=True) for s in shows for n in range(50)])
            Booking.objects.bulk_create([
                Booking(user=user, seat=s, movie=movie, theater=s.theater, amount=200,
                        booked_at=now - timedelta(minutes=random.randrange(525600)))
                for s in seats])
            self.stdout.write(f"Seeded {(batch + 1) * 5000}")
        field.auto_now_add = True

    def measure(self):
        with connection.cursor() as cursor:
            cursor.execute("ANALYZE")
        results = {}
        for days in (7, 30):
            times = []
            for _ in range(10):
                started = time.perf_counter()
                list(Booking.objects.filter(status="confirmed",
                                            booked_at__gte=timezone.now() - timedelta(days=days))
                     .annotate(day=TruncDate("booked_at")).values("day")
                     .annotate(total=Sum("amount"), count=Count("id")))
                times.append((time.perf_counter() - started) * 1000)
            results[days] = statistics.median(times)
        return results
