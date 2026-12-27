import hashlib
import json

from django.conf import settings
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from . import payments
from .tickets import build_ticket
from .models import Movie, Payment, Seat, Theater, WebhookEvent


def movie_list(request):
    search_query = request.GET.get('search')
    movies = Movie.objects.all()
    if search_query:
        movies = movies.filter(name__icontains=search_query)
    return render(request, 'movies/movie_list.html', {'movies': movies})


def theater_list(request, movie_id):
    movie = get_object_or_404(Movie, id=movie_id)
    shows = Theater.objects.filter(movie=movie, time__gt=timezone.now()).order_by('time')
    return render(request, 'movies/theater_list.html', {'movie': movie, 'theaters': shows})


def seat_states(show, user):
    seats = sorted(show.seats.all(), key=lambda s: (s.seat_number[:1], len(s.seat_number), s.seat_number))
    for seat in seats:
        if seat.is_booked:
            seat.state = 'booked'
        elif payments.held_by_other(seat, user.id):
            seat.state = 'reserved'
        elif seat.held_by_id == user.id and seat.held_until and seat.held_until > timezone.now():
            seat.state = 'mine'
        else:
            seat.state = 'available'
    return seats


@login_required(login_url='/login/')
def book_seats(request, theater_id):
    show = get_object_or_404(Theater, id=theater_id)
    if show.time <= timezone.now():
        return redirect('theater_list', movie_id=show.movie_id)
    if request.method == 'POST':
        ids = [int(v) for v in request.POST.getlist('seats') if v.isdigit()]
        try:
            payments.hold_seats(show.id, request.user, ids)
            return redirect('checkout', theater_id=show.id)
        except payments.SeatError as error:
            messages.error(request, str(error))
            return redirect('book_seats', theater_id=show.id)
    return render(request, 'movies/seat_selection.html',
                  {'theaters': show, 'seats': seat_states(show, request.user)})


@login_required(login_url='/login/')
def seat_status(request, theater_id):
    show = get_object_or_404(Theater, id=theater_id)
    return JsonResponse({str(s.id): s.state for s in seat_states(show, request.user)})


@login_required(login_url='/login/')
def checkout(request, theater_id):
    show = get_object_or_404(Theater, id=theater_id)
    try:
        payment, seats = payments.start_payment(show.id, request.user)
    except payments.SeatError as error:
        messages.error(request, str(error))
        return redirect('book_seats', theater_id=show.id)
    left = min(s.held_until for s in seats) - timezone.now()
    return render(request, 'movies/checkout.html', {
        'show': show, 'seats': seats, 'payment': payment,
        'key_id': settings.RAZORPAY_KEY_ID,
        'seconds_left': max(1, int(left.total_seconds())),
    })


@login_required(login_url='/login/')
@require_POST
def payment_success(request, payment_id):
    payment = get_object_or_404(Payment, id=payment_id, user=request.user)
    data = {key: request.POST.get(key, '') for key in
            ('razorpay_order_id', 'razorpay_payment_id', 'razorpay_signature')}
    try:
        if data['razorpay_order_id'] != payment.order_id:
            raise ValueError('Order mismatch')
        client = payments.razorpay_client()
        client.utility.verify_payment_signature(data)
        paid = client.payment.fetch(data['razorpay_payment_id'])
        if paid['status'] != 'captured' or paid['amount'] != int(payment.amount * 100):
            raise ValueError('Payment not captured')
    except Exception:
        messages.error(request, 'Payment could not be verified yet. Check again shortly.')
        return redirect('my_tickets')
    if payments.confirm_payment(payment.id, data['razorpay_payment_id']):
        messages.success(request, 'Booking confirmed!')
    else:
        messages.error(request, 'Seats were no longer available. Your payment will be refunded.')
    return redirect('my_tickets')


@login_required(login_url='/login/')
@require_POST
def payment_closed(request, payment_id):
    payment = get_object_or_404(Payment, id=payment_id, user=request.user)
    status = 'failed' if request.POST.get('outcome') == 'failed' else 'cancelled'
    payments.close_payment(payment.id, status)
    return JsonResponse({'ok': True})


@csrf_exempt
@require_POST
def razorpay_webhook(request):
    body = request.body.decode('utf-8')
    try:
        payments.razorpay_client().utility.verify_webhook_signature(
            body, request.headers.get('X-Razorpay-Signature', ''),
            settings.RAZORPAY_WEBHOOK_SECRET or '')
        data = json.loads(body)
    except Exception:
        return HttpResponse(status=400)

    event_id = (request.headers.get('X-Razorpay-Event-Id')
                or hashlib.sha256(request.body).hexdigest())
    event, _ = WebhookEvent.objects.get_or_create(
        event_id=event_id, defaults={'event_type': data.get('event', '')[:50]})
    if event.processed:
        return HttpResponse('Duplicate ignored')

    entity = data.get('payload', {}).get('payment', {}).get('entity', {})
    payment = Payment.objects.filter(order_id=entity.get('order_id')).first()
    if payment:
        if data.get('event') == 'payment.captured' and entity.get('amount') == int(payment.amount * 100):
            payments.confirm_payment(payment.id, entity['id'])
        elif data.get('event') == 'payment.failed':
            payments.close_payment(payment.id, 'failed')
    event.processed = True
    event.save(update_fields=['processed'])
    return HttpResponse('OK')


@login_required(login_url='/login/')
def my_tickets(request):
    history = Payment.objects.filter(user=request.user).order_by('-created_at').prefetch_related(
        'bookings__movie', 'bookings__theater', 'bookings__seat')
    return render(request, 'movies/my_tickets.html', {'payments': history})


@login_required(login_url='/login/')
def download_ticket(request, payment_id):
    payment = get_object_or_404(Payment, id=payment_id, user=request.user, status='success')
    if not payment.bookings.filter(status='confirmed').exists():
        return redirect('my_tickets')
    response = HttpResponse(build_ticket(payment), content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="ticket_{payment.id}.pdf"'
    return response


@staff_member_required
def verify_ticket(request, reference):
    payment = get_object_or_404(Payment, reference=reference)
    bookings = payment.bookings.filter(status='confirmed') if payment.status == 'success' else []
    return render(request, 'movies/verify_ticket.html', {'bookings': bookings})
