"""Search, filters, recommendations, movie page and reviews."""
import re

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Avg, Count, Exists, F, IntegerField, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST

from .models import Booking, Genre, Language, Movie, Review, Theater

SLOTS = {"morning": (0, 12), "afternoon": (12, 17), "evening": (17, 24)}
SORTS = {
    "newest": [F("release_date").desc(nulls_last=True), "name"],
    "popularity": ["-popularity", "name"],
    "rating": ["-rating", "name"],
    "price_low": [F("min_price").asc(nulls_last=True), "name"],
    "price_high": [F("min_price").desc(nulls_last=True), "name"],
}
HIDE_AFTER_REPORTS = 3


def with_popularity(queryset):
    sold = (Booking.objects.filter(movie=OuterRef("pk"), status="confirmed")
            .values("movie").annotate(total=Count("id")).values("total"))
    return queryset.annotate(
        popularity=Coalesce(Subquery(sold, output_field=IntegerField()), 0))


def _date(value):
    try:
        return parse_date(value or "")
    except ValueError:
        return None


def recommended_for(request, limit=4):
    """Movies sharing genres or languages with booked or recently viewed ones."""
    seen = list(request.session.get("recently_viewed", []))
    if request.user.is_authenticated:
        seen += list(Booking.objects.filter(user=request.user, status="confirmed")
                     .values_list("movie_id", flat=True))
    if not seen:
        return list(with_popularity(Movie.objects.all()).order_by("-popularity", "-rating")[:limit])
    genres = Genre.objects.filter(movies__id__in=seen).values("id")
    languages = Language.objects.filter(movies__id__in=seen).values("id")
    related = Movie.objects.filter(
        Q(genres__in=genres) | Q(languages__in=languages)).values("pk")
    return list(Movie.objects.filter(pk__in=related).exclude(pk__in=seen)
                .annotate(score=Count("genres", filter=Q(genres__in=genres), distinct=True))
                .order_by("-score", "-rating")[:limit])


def movie_list(request):
    p = request.GET
    movies = Movie.objects.all()
    search = p.get("search", "").strip()
    if search:
        movies = movies.filter(name__icontains=search)
    if p.get("genre", "").isdigit():
        movies = movies.filter(genres__id=p["genre"])
    if p.get("language", "").isdigit():
        movies = movies.filter(languages__id=p["language"])
    if p.get("rating", "").isdigit():
        movies = movies.filter(rating__gte=int(p["rating"]))
    if _date(p.get("release_date")):
        movies = movies.filter(release_date=_date(p.get("release_date")))

    # City, theater, date and timing must all match the same upcoming show.
    conditions = {}
    if p.get("city"):
        conditions["city"] = p["city"]
    if p.get("theater"):
        conditions["name"] = p["theater"]
    if _date(p.get("show_date")):
        conditions["time__date"] = _date(p.get("show_date"))
    if p.get("timing") in SLOTS:
        start, end = SLOTS[p["timing"]]
        conditions.update(time__hour__gte=start, time__hour__lt=end)
    shows = Theater.objects.filter(
        movie=OuterRef("pk"), time__gt=timezone.now(), **conditions)
    if conditions:
        movies = movies.filter(Exists(shows))

    sort = p.get("sort") if p.get("sort") in SORTS else "newest"
    movies = (with_popularity(movies)
              .annotate(min_price=Subquery(shows.order_by("price").values("price")[:1]))
              .order_by(*SORTS[sort]).prefetch_related("genres", "languages"))
    page = Paginator(movies, 8).get_page(p.get("page"))
    query = p.copy()
    query.pop("page", None)

    return render(request, "movies/movie_list.html", {
        "movies": page, "total": page.paginator.count, "f": p, "sort": sort,
        "query": query.urlencode(), "recommended": recommended_for(request),
        "genres": Genre.objects.order_by("name"),
        "languages": Language.objects.order_by("name"),
        "cities": Theater.objects.exclude(city="").values_list("city", flat=True)
                  .order_by("city").distinct(),
        "theaters": Theater.objects.values_list("name", flat=True).order_by("name").distinct(),
    })


def youtube_id(url):
    match = re.match(
        r"^https://(?:www\.|m\.)?(?:youtube\.com/(?:watch\?(?:.*&)?v=|embed/|shorts/)|youtu\.be/)"
        r"([A-Za-z0-9_-]{11})(?:[?&#/].*)?$", url or "")
    return match.group(1) if match else ""


def has_watched(user, movie):
    return user.is_authenticated and Booking.objects.filter(
        user=user, movie=movie, status="confirmed", theater__time__lte=timezone.now()).exists()


def update_rating(movie):
    average = movie.reviews.filter(is_hidden=False).aggregate(a=Avg("rating"))["a"]
    movie.rating = round(average * 2, 1) if average else 0
    movie.save(update_fields=["rating"])


def movie_detail(request, movie_id):
    movie = get_object_or_404(Movie.objects.prefetch_related(
        "genres", "languages", "cast_members", "posters"), pk=movie_id)
    viewed = [i for i in request.session.get("recently_viewed", []) if i != movie.id]
    request.session["recently_viewed"] = [movie.id] + viewed[:4]

    watched_booking = Booking.objects.filter(
        user=OuterRef("user"), movie=movie, status="confirmed",
        theater__time__lte=timezone.now())
    related = Movie.objects.filter(
        Q(genres__in=movie.genres.all()) | Q(languages__in=movie.languages.all())).values("pk")
    others = Movie.objects.exclude(pk=movie.pk)
    own = None
    if request.user.is_authenticated:
        own = movie.reviews.filter(user=request.user).first()

    return render(request, "movies/movie_detail.html", {
        "movie": movie,
        "video_id": youtube_id(movie.trailer_url),
        "reviews": movie.reviews.filter(is_hidden=False).select_related("user")
                   .annotate(verified=Exists(watched_booking)).order_by("-updated_at"),
        "own": own,
        "can_review": has_watched(request.user, movie),
        "sections": [
            ("Similar movies", with_popularity(others.filter(pk__in=related))
             .order_by("-popularity", "-rating")[:4]),
            ("Trending", with_popularity(others).order_by("-popularity", "-rating")[:4]),
            ("Recently released", others.filter(release_date__lte=timezone.localdate())
             .order_by("-release_date")[:4]),
        ],
    })


@login_required(login_url="/login/")
@require_POST
def save_review(request, movie_id):
    movie = get_object_or_404(Movie, pk=movie_id)
    rating = request.POST.get("rating", "")
    comment = request.POST.get("comment", "").strip()[:1000]
    if not has_watched(request.user, movie):
        messages.error(request, "You can review only after booking and watching this movie.")
    elif rating not in {"1", "2", "3", "4", "5"} or not comment:
        messages.error(request, "Choose a rating and write a comment.")
    else:
        Review.objects.update_or_create(
            movie=movie, user=request.user,
            defaults={"rating": int(rating), "comment": comment})
        update_rating(movie)
        messages.success(request, "Your review was saved.")
    return redirect("movie_detail", movie_id=movie.id)


@login_required(login_url="/login/")
@require_POST
def report_review(request, review_id):
    review = get_object_or_404(Review, pk=review_id, is_hidden=False)
    if review.user_id != request.user.id:
        review.reported_by.add(request.user)
        if review.reported_by.count() >= HIDE_AFTER_REPORTS:
            review.is_hidden = True
            review.save(update_fields=["is_hidden"])
            update_rating(review.movie)
        messages.success(request, "Thank you. The review was reported.")
    return redirect("movie_detail", movie_id=review.movie_id)
