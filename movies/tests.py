from datetime import timedelta
from threading import Barrier, Thread

from django.contrib.auth.models import User
from django.db import connection
from django.test import TransactionTestCase
from django.utils import timezone

from . import payments
from .models import Movie, Seat, Theater


class SeatConcurrencyTest(TransactionTestCase):
    def test_only_one_user_gets_the_seat(self):
        movie = Movie.objects.create(name="Test", cast="x", image="movies/x.png")
        show = Theater.objects.create(name="T", movie=movie, time=timezone.now() + timedelta(days=1))
        seat = Seat.objects.create(theater=show, seat_number="A1")
        users = [User.objects.create_user(f"u{i}") for i in range(5)]
        barrier, winners = Barrier(len(users)), []

        def attempt(user):
            barrier.wait()
            try:
                payments.hold_seats(show.id, user, [seat.id])
                winners.append(user.username)
            except payments.SeatError:
                pass
            finally:
                connection.close()

        threads = [Thread(target=attempt, args=(u,)) for u in users]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(len(winners), 1)
