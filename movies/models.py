import uuid

from django.contrib.auth.models import User
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class Genre(models.Model):
    name = models.CharField(max_length=100, unique=True)

    def __str__(self):
        return self.name


class Language(models.Model):
    name = models.CharField(max_length=100, unique=True)

    def __str__(self):
        return self.name


class CastMember(models.Model):
    name = models.CharField(max_length=100)

    def __str__(self):
        return self.name


class Movie(models.Model):
    name = models.CharField(max_length=255, db_index=True)
    image = models.ImageField(upload_to="movies/")
    rating = models.DecimalField(max_digits=3, decimal_places=1, default=0)
    cast = models.TextField()
    description = models.TextField(blank=True, null=True)
    genres = models.ManyToManyField(Genre, blank=True, related_name="movies")
    languages = models.ManyToManyField(Language, blank=True, related_name="movies")
    cast_members = models.ManyToManyField(CastMember, blank=True, related_name="movies")
    release_date = models.DateField(null=True, blank=True, db_index=True)
    duration = models.PositiveIntegerField(default=0, help_text="Minutes")
    certification = models.CharField(
        max_length=5, blank=True, choices=[(c, c) for c in ("U", "UA", "A", "S")])
    trailer_url = models.URLField(blank=True)

    def __str__(self):
        return self.name


class Poster(models.Model):
    movie = models.ForeignKey(Movie, on_delete=models.CASCADE, related_name="posters")
    image_url = models.URLField()


class Theater(models.Model):
    """One show: a theater, a movie and a time."""
    name = models.CharField(max_length=255)
    movie = models.ForeignKey(Movie, on_delete=models.CASCADE, related_name="theaters")
    time = models.DateTimeField(db_index=True)
    city = models.CharField(max_length=100, blank=True, db_index=True)
    screen = models.CharField(max_length=50, default="Screen 1")
    price = models.DecimalField(max_digits=8, decimal_places=2, default=200)

    def __str__(self):
        return f"{self.name} - {self.movie.name} at {self.time}"


class Seat(models.Model):
    theater = models.ForeignKey(Theater, on_delete=models.CASCADE, related_name="seats")
    seat_number = models.CharField(max_length=10)
    is_booked = models.BooleanField(default=False)
    # Temporary 2-minute hold
    held_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name="held_seats")
    held_until = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.seat_number} in {self.theater.name}"


class Payment(models.Model):
    """One payment can cover several seat bookings."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="payments")
    reference = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    order_id = models.CharField(max_length=100, unique=True)
    transaction_id = models.CharField(max_length=150, unique=True, null=True, blank=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(max_length=20, default="created", choices=[
        (s, s.title()) for s in ("created", "success", "failed", "cancelled", "refunded")])
    ticket_emailed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    def __str__(self):
        return f"{self.order_id} - {self.status}"


class Booking(models.Model):
    STATUSES = [(s, s.title()) for s in ("pending", "confirmed", "cancelled", "expired")]

    user = models.ForeignKey(User, on_delete=models.CASCADE)
    seat = models.ForeignKey(Seat, on_delete=models.CASCADE, related_name="bookings")
    movie = models.ForeignKey(Movie, on_delete=models.CASCADE)
    theater = models.ForeignKey(Theater, on_delete=models.CASCADE)
    booked_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=10, choices=STATUSES, default="confirmed")
    amount = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    payment = models.ForeignKey(
        Payment, null=True, blank=True, on_delete=models.SET_NULL, related_name="bookings")

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=["seat"], condition=models.Q(status__in=["pending", "confirmed"]),
            name="one_active_booking_per_seat")]
        indexes = [
            models.Index(fields=["status", "booked_at"], name="booking_status_date"),
            models.Index(fields=["booked_at"], name="booking_date"),
        ]
        permissions = [("view_dashboard", "Can view the admin dashboard")]

    def __str__(self):
        return f"Booking by {self.user.username} for {self.seat.seat_number} at {self.theater.name}"


class Review(models.Model):
    movie = models.ForeignKey(Movie, on_delete=models.CASCADE, related_name="reviews")
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)])
    comment = models.TextField(max_length=1000)
    is_hidden = models.BooleanField(default=False)
    reported_by = models.ManyToManyField(User, blank=True, related_name="reported_reviews")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=["movie", "user"], name="one_review_per_user")]


class WebhookEvent(models.Model):
    event_id = models.CharField(max_length=100, unique=True)
    event_type = models.CharField(max_length=50)
    processed = models.BooleanField(default=False)
    received_at = models.DateTimeField(auto_now_add=True)
