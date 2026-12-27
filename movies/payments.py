"""Seat holds and payment confirmation. Every seat change locks the show first."""
from datetime import timedelta

import razorpay
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import Booking, Payment, Seat, Theater

HOLD_SECONDS = 120


class SeatError(Exception):
    pass


def razorpay_client():
    if not (settings.RAZORPAY_KEY_ID and settings.RAZORPAY_KEY_SECRET):
        raise SeatError("Razorpay keys are missing.")
    return razorpay.Client(auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET))


def lock_show(theater_id):
    return Theater.objects.select_for_update().get(pk=theater_id)


def held_by_other(seat, user_id):
    return bool(seat.held_until and seat.held_until > timezone.now()
                and seat.held_by_id != user_id)


def my_holds(theater, user):
    return Seat.objects.filter(theater=theater, held_by=user, is_booked=False,
                               held_until__gt=timezone.now()).order_by("id")


@transaction.atomic
def hold_seats(theater_id, user, seat_ids):
    show = lock_show(theater_id)
    if show.time <= timezone.now():
        raise SeatError("This show has already started.")
    seats = list(Seat.objects.filter(theater=show, id__in=seat_ids))
    if not seats or len(seats) != len(set(seat_ids)):
        raise SeatError("Please select valid seats.")
    if any(s.is_booked or held_by_other(s, user.id) for s in seats):
        raise SeatError("Some seats were just taken. Please choose again.")
    # Keep the old timer if the selection has not changed.
    current = {s.id: s.held_until for s in my_holds(show, user)}
    if set(current) == {s.id for s in seats}:
        return
    Seat.objects.filter(theater=show, held_by=user).update(held_by=None, held_until=None)
    Seat.objects.filter(id__in=[s.id for s in seats]).update(
        held_by=user, held_until=timezone.now() + timedelta(seconds=HOLD_SECONDS))


@transaction.atomic
def start_payment(theater_id, user):
    show = lock_show(theater_id)
    seats = list(my_holds(show, user))
    if not seats:
        raise SeatError("Your seat hold has expired. Please select again.")
    ids = {s.id for s in seats}

    # Reuse the open order for the same seats (page refresh).
    for payment in Payment.objects.filter(user=user, status="created"):
        if set(payment.bookings.filter(status="pending")
               .values_list("seat_id", flat=True)) == ids:
            return payment, seats

    Booking.objects.filter(seat_id__in=ids, status="pending").update(status="expired")
    amount = show.price * len(seats)
    order = razorpay_client().order.create(
        {"amount": int(amount * 100), "currency": "INR"})
    payment = Payment.objects.create(user=user, order_id=order["id"], amount=amount)
    Booking.objects.bulk_create([
        Booking(user=user, seat=seat, movie=show.movie, theater=show,
                status="pending", amount=show.price, payment=payment)
        for seat in seats])
    return payment, seats


@transaction.atomic
def confirm_payment(payment_id, transaction_id):
    """Safe to call many times. Returns True if the seats are booked."""
    first = Payment.objects.get(pk=payment_id).bookings.first()
    lock_show(first.theater_id)
    payment = Payment.objects.select_for_update().get(pk=payment_id)
    bookings = list(payment.bookings.select_related("seat"))
    if payment.status in ("success", "refunded"):
        return all(b.status == "confirmed" for b in bookings)

    payment.status = "success"
    payment.transaction_id = transaction_id
    payment.save()
    ids = [b.seat_id for b in bookings]

    if any(b.seat.is_booked or held_by_other(b.seat, payment.user_id) for b in bookings):
        # Paid too late: cancel so the money can be refunded.
        payment.bookings.update(status="cancelled")
        return False

    Booking.objects.filter(seat_id__in=ids, status="pending").exclude(
        payment=payment).update(status="expired")
    payment.bookings.update(status="confirmed")
    Seat.objects.filter(id__in=ids).update(is_booked=True, held_by=None, held_until=None)

    # Email in the background; booking never waits for it.
    from .tasks import send_ticket_email
    transaction.on_commit(lambda: send_ticket_email.delay(payment_id), robust=True)
    return True


@transaction.atomic
def close_payment(payment_id, status):
    """Failed or cancelled: release the seats. A successful payment is never changed."""
    first = Payment.objects.get(pk=payment_id).bookings.first()
    lock_show(first.theater_id)
    payment = Payment.objects.select_for_update().get(pk=payment_id)
    if payment.status in ("success", "refunded"):
        return
    payment.status = status
    payment.save(update_fields=["status"])
    pending = payment.bookings.filter(status="pending")
    Seat.objects.filter(id__in=pending.values("seat_id"), held_by=payment.user,
                        is_booked=False).update(held_by=None, held_until=None)
    pending.update(status="expired")
