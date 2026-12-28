from django.contrib import admin
from django.db import transaction

from .models import (Booking, CastMember, Genre, Language, Movie, Payment, Poster,
                     Review, Seat, Theater, WebhookEvent)

admin.site.register([Genre, Language, CastMember, Review])


class PosterInline(admin.TabularInline):
    model = Poster
    extra = 1


@admin.register(Movie)
class MovieAdmin(admin.ModelAdmin):
    list_display = ['name', 'rating', 'release_date', 'certification']
    search_fields = ['name']
    filter_horizontal = ['genres', 'languages', 'cast_members']
    inlines = [PosterInline]


@admin.action(description='Create seats A1 to E10')
def create_seats(modeladmin, request, queryset):
    for show in queryset:
        have = set(show.seats.values_list('seat_number', flat=True))
        Seat.objects.bulk_create([
            Seat(theater=show, seat_number=f'{row}{n}')
            for row in 'ABCDE' for n in range(1, 11) if f'{row}{n}' not in have])


@admin.register(Theater)
class TheaterAdmin(admin.ModelAdmin):
    list_display = ['name', 'movie', 'time', 'city', 'price']
    actions = [create_seats]


@admin.register(Seat)
class SeatAdmin(admin.ModelAdmin):
    list_display = ['theater', 'seat_number', 'is_booked', 'held_until']


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = ['user', 'seat', 'movie', 'theater', 'status', 'booked_at']
    list_filter = ['status']


@admin.action(description='Cancel and refund (simulated)')
def refund(modeladmin, request, queryset):
    with transaction.atomic():
        for payment in queryset.select_for_update().filter(status='success'):
            Seat.objects.filter(bookings__payment=payment, bookings__status='confirmed').update(is_booked=False)
            payment.bookings.filter(status='confirmed').update(status='cancelled')
            payment.status = 'refunded'
            payment.save(update_fields=['status'])


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    actions = [refund]
    list_display = ['order_id', 'user', 'amount', 'status', 'transaction_id', 'created_at']
    list_filter = ['status']


@admin.register(WebhookEvent)
class WebhookEventAdmin(admin.ModelAdmin):
    list_display = ['event_type', 'processed', 'received_at']
