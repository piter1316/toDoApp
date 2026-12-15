from decimal import Decimal, InvalidOperation

import requests
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_date

from .models import Media, Genre, Season, Episode


TMDB_API_URL = "https://api.themoviedb.org/3"


class TMDBError(Exception):
    pass


def tmdb_get(endpoint, params=None):
    token = getattr(settings, "TMDB_API_READ_ACCESS_TOKEN", "")
    if not token:
        raise TMDBError(
            "Brak TMDB_API_READ_ACCESS_TOKEN w settings.py."
        )

    request_params = {"language": "pl-PL"}
    if params:
        request_params.update(params)

    try:
        response = requests.get(
            TMDB_API_URL + endpoint,
            headers={
                "Authorization": "Bearer " + token,
                "accept": "application/json",
            },
            params=request_params,
            timeout=20
        )
    except requests.RequestException as exc:
        raise TMDBError("Nie udało się połączyć z TMDB: {}".format(exc))

    if response.status_code == 401:
        raise TMDBError("TMDB odrzuciło token API. Sprawdź jego poprawność.")
    if response.status_code == 404:
        raise TMDBError("Nie znaleziono wskazanego tytułu w TMDB.")
    if response.status_code == 429:
        raise TMDBError("TMDB ograniczyło liczbę zapytań. Spróbuj później.")
    if response.status_code != 200:
        raise TMDBError(
            "TMDB zwróciło błąd HTTP {}.".format(response.status_code)
        )

    try:
        return response.json()
    except ValueError:
        raise TMDBError("TMDB zwróciło nieprawidłową odpowiedź JSON.")


def _date(value):
    return parse_date(value) if value else None


def _decimal(value):
    if value in (None, ""):
        return None
    try:
        return Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None


def search_tmdb(query, media_type="all"):
    results = []

    types = ["movie", "tv"] if media_type == "all" else [media_type]

    for current_type in types:
        endpoint = "/search/movie" if current_type == "movie" else "/search/tv"
        data = tmdb_get(endpoint, {
            "query": query,
            "include_adult": "false",
            "page": 1
        })

        for item in data.get("results", []):
            item["media_type"] = current_type
            item["display_title"] = (
                item.get("title") if current_type == "movie"
                else item.get("name")
            )
            item["display_date"] = (
                item.get("release_date") if current_type == "movie"
                else item.get("first_air_date")
            )
            date_str = item["display_date"] or ""
            item["year"] = (
                int(date_str[:4])
                if len(date_str) >= 4 and date_str[:4].isdigit()
                else None
            )
            item["display_original_title"] = (
                item.get("original_title") if current_type == "movie"
                else item.get("original_name")
            )
            results.append(item)

    results.sort(
        key=lambda item: item.get("popularity") or 0,
        reverse=True
    )
    return results


@transaction.atomic
def import_tmdb_media(tmdb_id, media_type, user):
    if media_type not in (Media.TYPE_MOVIE, Media.TYPE_TV):
        raise TMDBError("Nieprawidłowy rodzaj tytułu.")

    endpoint = (
        "/movie/{}".format(tmdb_id)
        if media_type == Media.TYPE_MOVIE
        else "/tv/{}".format(tmdb_id)
    )
    details = tmdb_get(endpoint)

    if media_type == Media.TYPE_MOVIE:
        title = details.get("title") or details.get("original_title") or ""
        original_title = details.get("original_title") or ""
        release_date = _date(details.get("release_date"))
        first_air_date = None
        last_air_date = None
        runtime = details.get("runtime")
        episode_runtime = None
    else:
        title = details.get("name") or details.get("original_name") or ""
        original_title = details.get("original_name") or ""
        release_date = None
        first_air_date = _date(details.get("first_air_date"))
        last_air_date = _date(details.get("last_air_date"))
        runtime = None
        runtimes = details.get("episode_run_time") or []
        episode_runtime = runtimes[0] if runtimes else None

    defaults = {
        "title": title,
        "original_title": original_title,
        "overview": details.get("overview") or "",
        "original_language": details.get("original_language") or "",
        "release_date": release_date,
        "first_air_date": first_air_date,
        "last_air_date": last_air_date,
        "runtime_minutes": runtime,
        "default_episode_runtime_minutes": episode_runtime,
        "poster_path": details.get("poster_path") or "",
        "backdrop_path": details.get("backdrop_path") or "",
        "tmdb_vote_average": _decimal(details.get("vote_average")),
        "tmdb_synced_at": timezone.now(),
    }

    media, created = Media.objects.get_or_create(
        user=user,
        media_type=media_type,
        tmdb_id=tmdb_id,
        defaults=defaults,
    )

    # Aktualizujemy dane katalogowe, ale nie ruszamy statusu, oceny i notatek.
    for field, value in defaults.items():
        setattr(media, field, value)
    media.save()

    genre_objects = []
    for genre_data in details.get("genres", []):
        genre, unused = Genre.objects.update_or_create(
            media_type=media_type,
            tmdb_id=genre_data["id"],
            defaults={"name": genre_data.get("name") or ""}
        )
        genre_objects.append(genre)
    media.genres.set(genre_objects)

    if media_type == Media.TYPE_TV:
        Season.objects.filter(media=media, season_number=0).delete()
        Episode.objects.filter(season__media=media, episode_number__lte=0).delete()

        for season_summary in details.get("seasons", []):
            season_number = season_summary.get("season_number")
            if season_number is None or season_number <= 0:
                continue

            season_data = tmdb_get(
                "/tv/{}/season/{}".format(tmdb_id, season_number)
            )

            season_defaults = {
                "tmdb_id": season_data.get("id"),
                "name": season_data.get("name") or "",
                "overview": season_data.get("overview") or "",
                "air_date": _date(season_data.get("air_date")),
                "poster_path": season_data.get("poster_path") or "",
                "tmdb_synced_at": timezone.now(),
            }

            season, unused = Season.objects.update_or_create(
                media=media,
                season_number=season_number,
                defaults=season_defaults
            )

            for episode_data in season_data.get("episodes", []):
                episode_number = episode_data.get("episode_number")
                if episode_number is None or episode_number <= 0:
                    continue
                if episode_data.get("episode_type") == "special":
                    continue

                episode_defaults = {
                    "tmdb_id": episode_data.get("id"),
                    "name": episode_data.get("name") or "",
                    "overview": episode_data.get("overview") or "",
                    "air_date": _date(episode_data.get("air_date")),
                    "runtime_minutes": episode_data.get("runtime"),
                    "still_path": episode_data.get("still_path") or "",
                    "tmdb_vote_average": _decimal(
                        episode_data.get("vote_average")
                    ),
                    "tmdb_synced_at": timezone.now(),
                }

                Episode.objects.update_or_create(
                    season=season,
                    episode_number=episode_number,
                    defaults=episode_defaults
                )

    return media, created
