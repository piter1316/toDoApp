from django.contrib import admin

from .models import (
    Media, Genre, Season, Episode, ViewingSession, ViewingEntry
)


class EpisodeInline(admin.TabularInline):
    model = Episode
    extra = 0


class SeasonInline(admin.TabularInline):
    model = Season
    extra = 0


@admin.register(Media)
class MediaAdmin(admin.ModelAdmin):
    list_display = ("title", "media_type", "year", "status", "personal_rating")
    list_filter = ("media_type", "status", "genres")
    search_fields = ("title", "original_title", "tmdb_id")
    inlines = [SeasonInline]


@admin.register(Season)
class SeasonAdmin(admin.ModelAdmin):
    list_display = ("media", "season_number", "name")
    list_filter = ("media",)
    inlines = [EpisodeInline]


@admin.register(Episode)
class EpisodeAdmin(admin.ModelAdmin):
    list_display = ("season", "episode_number", "name", "runtime_minutes")
    search_fields = ("name", "season__media__title")


class ViewingEntryInline(admin.TabularInline):
    model = ViewingEntry
    extra = 0


@admin.register(ViewingSession)
class ViewingSessionAdmin(admin.ModelAdmin):
    list_display = ("watched_at",)
    date_hierarchy = "watched_at"
    inlines = [ViewingEntryInline]


admin.site.register(Genre)
admin.site.register(ViewingEntry)
