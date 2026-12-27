from datetime import timedelta

from celery import shared_task
from django.core.mail import EmailMessage
from django.utils import timezone

from .models import Booking, Payment
from .tickets import build_ticket


@shared_task(autoretry_for=(Exception,), retry_backoff=60,
             retry_backoff_max=600, max_retries=5)
def send_ticket_email(payment_id):
    payment = Payment.objects.select_related("user").get(pk=payment_id)
    if payment.ticket_emailed_at:
        return "Already sent"
    if not payment.user.email or not payment.bookings.filter(status="confirmed").exists():
        return "Nothing to send"
    email = EmailMessage(
        subject="BookMySeat - your movie ticket",
        body=f"Hello {payment.user.username},\n\nYour booking is confirmed. "
             "Your ticket is attached.",
        to=[payment.user.email])
    email.attach(f"ticket_{payment.id}.pdf", build_ticket(payment), "application/pdf")
    email.send()
    Payment.objects.filter(pk=payment.pk).update(ticket_emailed_at=timezone.now())
    return f"Ticket emailed for payment {payment.id}"


@shared_task
def expire_pending_bookings():
    cutoff = timezone.now() - timedelta(minutes=15)
    count = Booking.objects.filter(status="pending", booked_at__lt=cutoff).update(status="expired")
    return f"Expired {count} bookings"
