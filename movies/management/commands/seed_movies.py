
from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.utils import timezone

from movies.models import Genre, Language, Movie, Theater, Seat


class Command(BaseCommand):
    help = "Add sample Indian movies, genres, languages and Ahmedabad shows"

    def handle(self, *args, **options):
        genres = [
            "Action", "Comedy", "Drama", "Thriller", "Science Fiction"
        ]

        languages = ["Hindi", "Gujarati", "Tamil", "Telugu"]

        genre_objects = {
            name: Genre.objects.get_or_create(name=name)[0]
            for name in genres
        }

        language_objects = {
            name: Language.objects.get_or_create(name=name)[0]
            for name in languages
        }

        movies = [
            {
                "name": "3 Idiots",
                "rating": "8.4",
                "cast": "Aamir Khan, R. Madhavan, Sharman Joshi",
                "description": "Three engineering students challenge the traditional education system and discover the meaning of success and friendship.",
                "release_date": "2009-12-25",
                "duration": 170,
                "certification": "UA",
                "genres": ["Comedy", "Drama"],
                "languages": ["Hindi"],
            },
            {
                "name": "Dangal",
                "rating": "8.3",
                "cast": "Aamir Khan, Fatima Sana Shaikh, Sanya Malhotra",
                "description": "A former wrestler trains his daughters to become competitive wrestlers.",
                "release_date": "2016-12-23",
                "duration": 161,
                "certification": "U",
                "genres": ["Drama", "Action"],
                "languages": ["Hindi"],
            },
            {
                "name": "Drishyam",
                "rating": "8.2",
                "cast": "Ajay Devgn, Shriya Saran, Tabu",
                "description": "A family man goes to extraordinary lengths to protect his family.",
                "release_date": "2015-07-31",
                "duration": 163,
                "certification": "UA",
                "genres": ["Thriller", "Drama"],
                "languages": ["Hindi"],
            },
            {
                "name": "Jawan",
                "rating": "7.0",
                "cast": "Shah Rukh Khan, Nayanthara, Vijay Sethupathi",
                "description": "A man takes on corruption and injustice through a series of dramatic missions.",
                "release_date": "2023-09-07",
                "duration": 169,
                "certification": "UA",
                "genres": ["Action", "Thriller"],
                "languages": ["Hindi", "Tamil", "Telugu"],
            },
            {
                "name": "Pathaan",
                "rating": "5.9",
                "cast": "Shah Rukh Khan, Deepika Padukone, John Abraham",
                "description": "An Indian spy returns to stop a dangerous mercenary organization.",
                "release_date": "2023-01-25",
                "duration": 146,
                "certification": "UA",
                "genres": ["Action", "Thriller"],
                "languages": ["Hindi"],
            },
            {
                "name": "RRR",
                "rating": "7.8",
                "cast": "N. T. Rama Rao Jr., Ram Charan, Alia Bhatt",
                "description": "A fictional story about two revolutionaries and their friendship.",
                "release_date": "2022-03-25",
                "duration": 187,
                "certification": "UA",
                "genres": ["Action", "Drama"],
                "languages": ["Telugu", "Hindi"],
            },
            {
                "name": "Kantara",
                "rating": "8.2",
                "cast": "Rishab Shetty, Kishore, Achyuth Kumar",
                "description": "A village story involving traditions, nature and a powerful local conflict.",
                "release_date": "2022-09-30",
                "duration": 148,
                "certification": "UA",
                "genres": ["Action", "Thriller"],
                "languages": ["Kannada"],
            },
            {
                "name": "12th Fail",
                "rating": "8.7",
                "cast": "Vikrant Massey, Medha Shankar, Anant V Joshi",
                "description": "An inspiring story of a young man who attempts to overcome difficult circumstances and become an IPS officer.",
                "release_date": "2023-10-27",
                "duration": 147,
                "certification": "UA",
                "genres": ["Drama"],
                "languages": ["Hindi"],
            },
            {
                "name": "Chhello Show",
                "rating": "7.4",
                "cast": "Bhavin Rabari, Bhavesh Shrimali, Richa Meena",
                "description": "A young boy in rural Gujarat discovers his passion for cinema.",
                "release_date": "2021-06-10",
                "duration": 110,
                "certification": "U",
                "genres": ["Drama"],
                "languages": ["Gujarati"],
            },
            {
                "name": "Vikram",
                "rating": "8.3",
                "cast": "Kamal Haasan, Vijay Sethupathi, Fahadh Faasil",
                "description": "A special investigation uncovers a dangerous criminal network.",
                "release_date": "2022-06-03",
                "duration": 175,
                "certification": "A",
                "genres": ["Action", "Thriller"],
                "languages": ["Tamil"],
            },
        ]

        created_movies = []

        for data in movies:
            movie, created = Movie.objects.get_or_create(
                name=data["name"],
                defaults={
                    "rating": Decimal(data["rating"]),
                    "cast": data["cast"],
                    "description": data["description"],
                    "release_date": data["release_date"],
                    "duration": data["duration"],
                    "certification": data["certification"],
                    "image": "",
                },
            )

            for genre in data["genres"]:
                movie.genres.add(genre_objects[genre])

            for language in data["languages"]:
                language_obj = Language.objects.filter(
                    name=language
                ).first()

                if language_obj:
                    movie.languages.add(language_obj)

            created_movies.append(movie)

            if created:
                self.stdout.write(f"Added movie: {movie.name}")
            else:
                self.stdout.write(f"Already exists: {movie.name}")

        cities = ["Ahmedabad"]

        theaters = [
            ("Cineplex Ahmedabad", "Screen 1", Decimal("200")),
            ("Grand Cinema Ahmedabad", "Screen 2", Decimal("250")),
            ("Movie World Ahmedabad", "Screen 1", Decimal("180")),
            ("Galaxy Multiplex Ahmedabad", "Screen 3", Decimal("300")),
            ("City Cinema Ahmedabad", "Screen 2", Decimal("220")),
        ]

        start_date = timezone.localdate() + timedelta(days=1)
        show_times = [10, 14, 18, 21]

        for movie in created_movies:
            for index, (theater_name, screen, price) in enumerate(theaters):
                show_date = start_date + timedelta(days=index % 4)

                for hour in show_times:
                    show_datetime = timezone.make_aware(
                        timezone.datetime.combine(
                            show_date,
                            timezone.datetime.min.time().replace(
                                hour=hour
                            ),
                        )
                    )

                    theater, created = Theater.objects.get_or_create(
                        name=theater_name,
                        movie=movie,
                        time=show_datetime,
                        defaults={
                            "city": cities[0],
                            "screen": screen,
                            "price": price,
                        },
                    )

                                       existing_seats = set(
                        Seat.objects.filter(
                            theater=theater
                        ).values_list("seat_number", flat=True)
                    )

                    missing_seats = [
                        Seat(
                            theater=theater,
                            seat_number=f"{row}{number}"
                        )
                        for row in ["A", "B", "C", "D", "E"]
                        for number in range(1, 11)
                        if f"{row}{number}" not in existing_seats
                    ]

                    if missing_seats:
                        Seat.objects.bulk_create(
                            missing_seats,
                            batch_size=100
                        )

        self.stdout.write(
            self.style.SUCCESS(
                "Sample movie catalog and theater shows created successfully."
            )
        )
