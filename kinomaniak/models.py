from django.conf import settings
from django.db import models
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, MaxValueValidator
from django.utils import timezone


class Media(models.Model):
    TYPE_MOVIE = "movie"
    TYPE_TV = "tv"

    MEDIA_TYPE_CHOICES = (
        (TYPE_MOVIE, "Film"),
        (TYPE_TV, "Serial"),
    )

    STATUS_WATCHLIST = "watchlist"
    STATUS_WATCHING = "watching"
    STATUS_COMPLETED = "completed"
    STATUS_PAUSED = "paused"
    STATUS_DROPPED = "dropped"

    STATUS_CHOICES = (
        (STATUS_WATCHLIST, "Do obejrzenia"),
        (STATUS_WATCHING, "W trakcie"),
        (STATUS_COMPLETED, "Obejrzany"),
        (STATUS_PAUSED, "Wstrzymany"),
        (STATUS_DROPPED, "Porzucony"),
    )

    tmdb_id = models.PositiveIntegerField(null=True, blank=True)
    media_type = models.CharField(max_length=10, choices=MEDIA_TYPE_CHOICES)

    title = models.CharField(max_length=255)
    original_title = models.CharField(max_length=255, blank=True)
    overview = models.TextField(blank=True)
    original_language = models.CharField(max_length=10, blank=True)

    release_date = models.DateField(null=True, blank=True)
    first_air_date = models.DateField(null=True, blank=True)
    last_air_date = models.DateField(null=True, blank=True)

    runtime_minutes = models.PositiveIntegerField(null=True, blank=True)
    default_episode_runtime_minutes = models.PositiveIntegerField(
        null=True, blank=True
    )

    poster_path = models.CharField(max_length=255, blank=True)
    backdrop_path = models.CharField(max_length=255, blank=True)
    tmdb_vote_average = models.DecimalField(
        max_digits=4, decimal_places=2, null=True, blank=True
    )
    tmdb_synced_at = models.DateTimeField(null=True, blank=True)

    genres = models.ManyToManyField(
        "Genre", blank=True, related_name="media"
    )

    status = models.CharField(
        max_length=15,
        choices=STATUS_CHOICES,
        default=STATUS_WATCHLIST
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="kinomaniak_media",
    )

    personal_rating = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(10)]
    )
    notes = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["title"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "media_type", "tmdb_id"],
                name="kinomaniak_unique_user_tmdb_media",
            )
        ]

    @property
    def year(self):
        value = (
            self.release_date
            if self.media_type == self.TYPE_MOVIE
            else self.first_air_date
        )
        return value.year if value else None

    def __str__(self):
        if self.year:
            return "{} ({})".format(self.title, self.year)
        return self.title


class Genre(models.Model):
    media_type = models.CharField(
        max_length=10, choices=Media.MEDIA_TYPE_CHOICES
    )
    tmdb_id = models.PositiveIntegerField()
    name = models.CharField(max_length=100)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["media_type", "tmdb_id"],
                name="kinomaniak_unique_tmdb_genre"
            )
        ]

    def __str__(self):
        return self.name


class Season(models.Model):
    media = models.ForeignKey(
        Media, on_delete=models.CASCADE, related_name="seasons"
    )
    tmdb_id = models.PositiveIntegerField(null=True, blank=True)
    season_number = models.PositiveSmallIntegerField()
    name = models.CharField(max_length=255, blank=True)
    overview = models.TextField(blank=True)
    air_date = models.DateField(null=True, blank=True)
    poster_path = models.CharField(max_length=255, blank=True)
    tmdb_synced_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["season_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["media", "season_number"],
                name="kinomaniak_unique_season_number"
            )
        ]

    def clean(self):
        if self.media_id and self.media.media_type != Media.TYPE_TV:
            raise ValidationError("Sezon może należeć wyłącznie do serialu.")

    def __str__(self):
        return "{} - sezon {}".format(self.media.title, self.season_number)


class Episode(models.Model):
    season = models.ForeignKey(
        Season, on_delete=models.CASCADE, related_name="episodes"
    )
    tmdb_id = models.PositiveIntegerField(null=True, blank=True)
    episode_number = models.PositiveSmallIntegerField()
    name = models.CharField(max_length=255, blank=True)
    overview = models.TextField(blank=True)
    air_date = models.DateField(null=True, blank=True)
    runtime_minutes = models.PositiveIntegerField(null=True, blank=True)
    still_path = models.CharField(max_length=255, blank=True)
    tmdb_vote_average = models.DecimalField(
        max_digits=4, decimal_places=2, null=True, blank=True
    )
    tmdb_synced_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["episode_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["season", "episode_number"],
                name="kinomaniak_unique_episode_number"
            )
        ]

    def __str__(self):
        return "{} S{:02d}E{:02d} - {}".format(
            self.season.media.title,
            self.season.season_number,
            self.episode_number,
            self.name
        )


class ViewingSession(models.Model):
    watched_at = models.DateTimeField(default=timezone.now, db_index=True)
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="kinomaniak_sessions",
    )

    class Meta:
        ordering = ["-watched_at"]

    def __str__(self):
        return "Seans {}".format(
            self.watched_at.strftime("%Y-%m-%d %H:%M")
        )


class ViewingEntry(models.Model):
    session = models.ForeignKey(
        ViewingSession, on_delete=models.CASCADE, related_name="entries"
    )
    media = models.ForeignKey(
        Media, on_delete=models.PROTECT, related_name="viewing_entries"
    )
    episode = models.ForeignKey(
        Episode,
        on_delete=models.PROTECT,
        related_name="viewing_entries",
        null=True,
        blank=True
    )
    watched_minutes = models.PositiveIntegerField(null=True, blank=True)
    completed = models.BooleanField(default=True)
    position = models.PositiveSmallIntegerField(default=0)
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["position", "id"]

    def clean(self):
        if not self.media_id:
            return

        if self.session_id and self.media.user_id != self.session.user_id:
            raise ValidationError("Seans i tytuł muszą należeć do tego samego użytkownika.")

        if self.media.media_type == Media.TYPE_MOVIE and self.episode_id:
            raise ValidationError({
                "episode": "Film nie może mieć przypisanego odcinka."
            })

        if self.media.media_type == Media.TYPE_TV and not self.episode_id:
            raise ValidationError({
                "episode": "Dla serialu należy wybrać odcinek."
            })

        if self.episode_id and self.episode.season.media_id != self.media_id:
            raise ValidationError({
                "episode": "Wybrany odcinek nie należy do tego serialu."
            })

    def save(self, *args, **kwargs):
        # Czas z TMDB jest wartością początkową. Po zapisaniu wpisu
        # późniejsza synchronizacja TMDB nie nadpisuje historii.
        if self.watched_minutes is None and self.media_id:
            if self.episode_id:
                self.watched_minutes = (
                        self.episode.runtime_minutes
                        or self.media.default_episode_runtime_minutes
                )
            else:
                self.watched_minutes = self.media.runtime_minutes

        self.full_clean()
        super(ViewingEntry, self).save(*args, **kwargs)

    def __str__(self):
        if self.episode_id:
            return "{} S{:02d}E{:02d}".format(
                self.media.title,
                self.episode.season.season_number,
                self.episode.episode_number
            )
        return self.media.title


class WatchedEpisode(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="kinomaniak_watched_episodes",
    )
    episode = models.ForeignKey(
        Episode,
        on_delete=models.CASCADE,
        related_name="user_watched_entries",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "episode"],
                name="kinomaniak_unique_user_watched_episode",
            )
        ]

    def __str__(self):
        return "{} - {}".format(self.user, self.episode)


class WatchedMovie(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="kinomaniak_watched_movies",
    )
    media = models.ForeignKey(
        Media,
        on_delete=models.CASCADE,
        related_name="user_watched_entries",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "media"],
                name="kinomaniak_unique_user_watched_movie",
            )
        ]

    def __str__(self):
        return "{} - {}".format(self.user, self.media)
