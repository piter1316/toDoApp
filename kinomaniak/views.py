from collections import defaultdict
from datetime import datetime, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Sum
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import Episode, Season, WatchedEpisode, WatchedMovie

from .forms import (
    MediaPersonalForm,
    ViewingEntryEditForm,
    ViewingSessionForm,
)
from .models import Media, ViewingEntry, ViewingSession
from .tmdb import TMDBError, import_tmdb_media, search_tmdb


def format_duration_minutes(minutes):
    if minutes is None:
        return "—"
    total_mins = int(minutes)
    hours = total_mins / 60
    hours_int = total_mins // 60
    rem_mins = total_mins % 60

    if total_mins >= 1440:
        days = total_mins / 1440
        return "{} min ({:.1f} godz., {:.1f} dni)".format(total_mins, hours, days)

    return "{} min ({} godz. {} min)".format(total_mins, hours_int, rem_mins)


def _build_duration_info(minutes, include_days=True):
    if minutes is None:
        return None
    total_mins = int(minutes)
    hours_int = total_mins // 60
    rem_mins = total_mins % 60
    hours_float = round(total_mins / 60, 1)
    days_float = round(total_mins / 1440, 1) if (include_days and total_mins >= 1440) else None

    return {
        "minutes": total_mins,
        "hours_int": hours_int,
        "rem_mins": rem_mins,
        "hours_float": hours_float,
        "days_float": days_float,
    }


@login_required
def home(request):
    today = timezone.localdate()
    entries = list(
        ViewingEntry.objects.filter(
            session__user=request.user,
            watched_minutes__isnull=False,
        ).select_related("session")
    )

    today_minutes = 0
    month_minutes = 0

    for entry in entries:
        local_dt = timezone.localtime(entry.session.watched_at)
        mins = entry.watched_minutes or 0

        if local_dt.date() == today:
            today_minutes += mins

        if local_dt.year == today.year and local_dt.month == today.month:
            month_minutes += mins

    today_hours = round(today_minutes / 60, 1)
    today_days = round(today_minutes / 1440, 1) if today_minutes >= 1440 else None

    month_hours = round(month_minutes / 60, 1)
    month_days = round(month_minutes / 1440, 1) if month_minutes >= 1440 else None

    latest_sessions = (
        ViewingSession.objects.filter(user=request.user)
        .prefetch_related(
            "entries__media",
            "entries__episode__season",
        )[:8]
    )

    user_media = Media.objects.filter(user=request.user)

    context = {
        "today_minutes": today_minutes,
        "today_hours": today_hours,
        "today_days": today_days,
        "month_minutes": month_minutes,
        "month_hours": month_hours,
        "month_days": month_days,
        "media_count": user_media.count(),
        "watchlist_count": user_media.filter(
            status=Media.STATUS_WATCHLIST
        ).count(),
        "watching_count": user_media.filter(
            status=Media.STATUS_WATCHING
        ).count(),
        "latest_sessions": latest_sessions,
    }
    return render(request, "kinomaniak/home.html", context)


def _media_list(request, template_name, status=None):
    media_list = Media.objects.filter(user=request.user).prefetch_related(
        "genres", "seasons__episodes"
    )

    if status:
        media_list = media_list.filter(status=status)

    query = request.GET.get("q", "").strip()
    media_type = request.GET.get("type", "").strip()

    if query:
        media_list = media_list.filter(title__icontains=query)

    if media_type in (Media.TYPE_MOVIE, Media.TYPE_TV):
        media_list = media_list.filter(media_type=media_type)

    media_items = list(media_list)
    tv_ids = [m.pk for m in media_items if m.media_type == Media.TYPE_TV]

    watched_by_media = {}
    if tv_ids:
        entry_rows = (
            ViewingEntry.objects.filter(
                session__user=request.user,
                media_id__in=tv_ids,
                episode__isnull=False,
                completed=True,
            )
            .values_list("media_id", "episode_id")
            .distinct()
        )
        for m_id, ep_id in entry_rows:
            watched_by_media.setdefault(m_id, set()).add(ep_id)

        quick_rows = (
            WatchedEpisode.objects.filter(
                user=request.user,
                episode__season__media_id__in=tv_ids,
            )
            .values_list("episode__season__media_id", "episode_id")
            .distinct()
        )
        for m_id, ep_id in quick_rows:
            watched_by_media.setdefault(m_id, set()).add(ep_id)

    for media in media_items:
        if media.media_type == Media.TYPE_TV:
            total_eps = sum(s.episodes.count() for s in media.seasons.all())
            watched_eps = len(watched_by_media.get(media.pk, set()))
            media.progress_count = watched_eps
            media.total_episodes = total_eps
            media.progress_percent = int(watched_eps * 100 / total_eps) if total_eps else 0
        else:
            media.progress_count = None
            media.total_episodes = None
            media.progress_percent = None

    return render(request, template_name, {
        "media_list": media_items,
        "query": query,
        "selected_type": media_type,
        "is_watching": status == Media.STATUS_WATCHING,
        "is_compact_mobile": status in (
            Media.STATUS_WATCHLIST,
            Media.STATUS_WATCHING,
            Media.STATUS_COMPLETED,
        ),
    })


@login_required
def library(request):
    return _media_list(request, "kinomaniak/library.html")


@login_required
def watchlist(request):
    return _media_list(
        request,
        "kinomaniak/library.html",
        Media.STATUS_WATCHLIST,
    )


@login_required
def watching(request):
    return _media_list(
        request,
        "kinomaniak/library.html",
        Media.STATUS_WATCHING,
    )


@login_required
def completed(request):
    return _media_list(
        request,
        "kinomaniak/library.html",
        Media.STATUS_COMPLETED,
    )


def _get_tv_progress_context(user, media):
    session_ep_ids = set(
        ViewingEntry.objects.filter(
            session__user=user,
            media=media,
            episode__isnull=False,
            completed=True,
        ).values_list("episode_id", flat=True).distinct()
    )
    quick_ep_ids = set(
        WatchedEpisode.objects.filter(
            user=user,
            episode__season__media=media,
        ).values_list("episode_id", flat=True)
    )
    watched_episode_ids = session_ep_ids | quick_ep_ids

    total_episodes = 0
    progress_count = 0
    if media.media_type == Media.TYPE_TV:
        total_episodes = sum(
            season.episodes.count() for season in media.seasons.all()
        )
        progress_count = len(watched_episode_ids)

    progress_percent = (
        int(progress_count * 100 / total_episodes)
        if total_episodes else 0
    )

    return {
        "watched_episode_ids": watched_episode_ids,
        "total_episodes": total_episodes,
        "progress_count": progress_count,
        "progress_percent": progress_percent,
    }


@login_required
def media_detail(request, pk):
    media = get_object_or_404(
        Media.objects.prefetch_related(
            "genres",
            "seasons__episodes",
        ),
        pk=pk,
        user=request.user,
    )
    is_ajax = request.headers.get("x-requested-with") == "XMLHttpRequest"

    if request.method == "POST":
        action = request.POST.get("action")

        if action == "toggle_episode" and media.media_type == Media.TYPE_TV:
            episode = get_object_or_404(
                Episode,
                pk=request.POST.get("episode_id"),
                season__media=media,
            )
            obj, created = WatchedEpisode.objects.get_or_create(
                user=request.user,
                episode=episode,
            )
            if created:
                _sync_media_status_on_watch(request.user, media)
            else:
                obj.delete()

            if is_ajax:
                progress_ctx = _get_tv_progress_context(request.user, media)
                progress_html = render_to_string(
                    "kinomaniak/_tv_progress.html",
                    progress_ctx,
                    request=request,
                )
                episode_html = render_to_string(
                    "kinomaniak/_episode_item.html",
                    {
                        "media": media,
                        "season": episode.season,
                        "episode": episode,
                        "watched_episode_ids": progress_ctx["watched_episode_ids"],
                    },
                    request=request,
                )
                settings_html = render_to_string(
                    "kinomaniak/_user_settings_box.html",
                    {"form": MediaPersonalForm(instance=media), "media": media},
                    request=request,
                )
                return JsonResponse({
                    "ok": True,
                    "target": "episode",
                    "episode_id": episode.id,
                    "episode_html": episode_html,
                    "progress_html": progress_html,
                    "settings_html": settings_html,
                })

            return redirect("kinomaniak:media_detail", pk=media.pk)

        if action == "toggle_season" and media.media_type == Media.TYPE_TV:
            season = get_object_or_404(
                Season.objects.prefetch_related("episodes"),
                pk=request.POST.get("season_id"),
                media=media,
            )
            ep_ids = list(season.episodes.values_list("id", flat=True))
            existing_ids = set(
                WatchedEpisode.objects.filter(
                    user=request.user,
                    episode_id__in=ep_ids,
                ).values_list("episode_id", flat=True)
            )
            if ep_ids and len(existing_ids) == len(ep_ids):
                WatchedEpisode.objects.filter(
                    user=request.user,
                    episode_id__in=ep_ids,
                ).delete()
            else:
                missing = [
                    WatchedEpisode(user=request.user, episode_id=eid)
                    for eid in ep_ids
                    if eid not in existing_ids
                ]
                WatchedEpisode.objects.bulk_create(missing, ignore_conflicts=True)
                _sync_media_status_on_watch(request.user, media)

            if is_ajax:
                progress_ctx = _get_tv_progress_context(request.user, media)
                progress_html = render_to_string(
                    "kinomaniak/_tv_progress.html",
                    progress_ctx,
                    request=request,
                )
                season_html = render_to_string(
                    "kinomaniak/_season_card.html",
                    {
                        "media": media,
                        "season": season,
                        "watched_episode_ids": progress_ctx["watched_episode_ids"],
                    },
                    request=request,
                )
                settings_html = render_to_string(
                    "kinomaniak/_user_settings_box.html",
                    {"form": MediaPersonalForm(instance=media), "media": media},
                    request=request,
                )
                return JsonResponse({
                    "ok": True,
                    "target": "season",
                    "season_id": season.id,
                    "season_html": season_html,
                    "progress_html": progress_html,
                    "settings_html": settings_html,
                })

            return redirect("kinomaniak:media_detail", pk=media.pk)

        if action == "toggle_movie" and media.media_type == Media.TYPE_MOVIE:
            obj, created = WatchedMovie.objects.get_or_create(
                user=request.user,
                media=media,
            )
            if created:
                _sync_media_status_on_watch(request.user, media)
            else:
                obj.delete()

            is_watched = (
                WatchedMovie.objects.filter(user=request.user, media=media).exists()
                or ViewingEntry.objects.filter(
                    session__user=request.user,
                    media=media,
                    episode__isnull=True,
                    completed=True,
                ).exists()
            )

            if is_ajax:
                movie_html = render_to_string(
                    "kinomaniak/_movie_watch_box.html",
                    {
                        "media": media,
                        "is_movie_watched": is_watched,
                    },
                    request=request,
                )
                settings_html = render_to_string(
                    "kinomaniak/_user_settings_box.html",
                    {"form": MediaPersonalForm(instance=media), "media": media},
                    request=request,
                )
                return JsonResponse({
                    "ok": True,
                    "target": "movie",
                    "movie_html": movie_html,
                    "settings_html": settings_html,
                })

            return redirect("kinomaniak:media_detail", pk=media.pk)

        form = MediaPersonalForm(request.POST, instance=media)
        if form.is_valid():
            form.save()
            messages.success(request, "Zapisano zmiany.")
            return redirect("kinomaniak:media_detail", pk=media.pk)
    else:
        form = MediaPersonalForm(instance=media)

    progress_ctx = _get_tv_progress_context(request.user, media)

    recent_entries = (
        media.viewing_entries.filter(session__user=request.user)
        .select_related("session", "episode__season")
        .order_by("-session__watched_at")[:15]
    )
    is_movie_watched = False
    if media.media_type == Media.TYPE_MOVIE:
        is_movie_watched = (
            WatchedMovie.objects.filter(user=request.user, media=media).exists()
            or ViewingEntry.objects.filter(
                session__user=request.user,
                media=media,
                episode__isnull=True,
                completed=True,
            ).exists()
        )

    return render(request, "kinomaniak/media_detail.html", {
        "media": media,
        "form": form,
        "watched_episode_ids": progress_ctx["watched_episode_ids"],
        "total_episodes": progress_ctx["total_episodes"],
        "progress_count": progress_ctx["progress_count"],
        "progress_percent": progress_ctx["progress_percent"],
        "recent_entries": recent_entries,
        "is_movie_watched": is_movie_watched,
    })


@login_required
def tmdb_search_view(request):
    query = request.GET.get("q", "").strip()
    media_type = request.GET.get("type", "all")
    results = []
    error = None

    if media_type not in ("all", "movie", "tv"):
        media_type = "all"

    if query:
        try:
            results = search_tmdb(query, media_type)
        except TMDBError as exc:
            error = str(exc)

    imported_ids = set(
        Media.objects.filter(user=request.user)
        .exclude(tmdb_id__isnull=True)
        .values_list("media_type", "tmdb_id")
    )

    return render(request, "kinomaniak/tmdb_search.html", {
        "query": query,
        "media_type": media_type,
        "results": results,
        "error": error,
        "imported_ids": imported_ids,
    })


@login_required
@require_POST
def tmdb_import_view(request):
    try:
        tmdb_id = int(request.POST.get("tmdb_id", ""))
        media_type = request.POST.get("media_type", "")
        media, created = import_tmdb_media(tmdb_id, media_type, request.user)
    except (ValueError, TypeError):
        messages.error(request, "Nieprawidłowy identyfikator TMDB.")
        return redirect("kinomaniak:tmdb_search")
    except TMDBError as exc:
        messages.error(request, str(exc))
        return redirect("kinomaniak:tmdb_search")

    if created:
        messages.success(request, "Dodano tytuł i pobrano dane z TMDB.")
    else:
        messages.success(request, "Zaktualizowano dane tytułu z TMDB.")

    return redirect("kinomaniak:media_detail", pk=media.pk)


@login_required
def session_add(request, media_id):
    media = get_object_or_404(Media, pk=media_id, user=request.user)
    form = ViewingSessionForm(
        media,
        request.POST or None,
    )

    if request.method == "POST" and form.is_valid():
        session = ViewingSession.objects.create(
            user=request.user,
            watched_at=form.cleaned_data["watched_at"],
            note=form.cleaned_data["note"],
        )

        if media.media_type == Media.TYPE_MOVIE:
            watched_minutes = form.cleaned_data.get("watched_minutes")
            if watched_minutes is None:
                watched_minutes = media.runtime_minutes

            ViewingEntry.objects.create(
                session=session,
                media=media,
                watched_minutes=watched_minutes,
            )
        else:
            for index, episode in enumerate(form.cleaned_data["episodes"]):
                ViewingEntry.objects.create(
                    session=session,
                    media=media,
                    episode=episode,
                    watched_minutes=(
                        episode.runtime_minutes
                        or media.default_episode_runtime_minutes
                    ),
                    position=index,
                )

        if media.status == Media.STATUS_WATCHLIST:
            media.status = Media.STATUS_WATCHING
            media.save(update_fields=["status", "updated_at"])

        messages.success(request, "Zapisano seans.")
        return redirect("kinomaniak:history")

    return render(request, "kinomaniak/session_form.html", {
        "media": media,
        "form": form,
    })


@login_required
def history(request):
    sessions = (
        ViewingSession.objects.filter(user=request.user)
        .prefetch_related(
            "entries__media",
            "entries__episode__season",
        )
    )
    return render(request, "kinomaniak/history.html", {
        "sessions": sessions,
    })


@login_required
def entry_edit(request, pk):
    entry = get_object_or_404(
        ViewingEntry.objects.select_related(
            "session", "media", "episode__season"
        ),
        pk=pk,
        session__user=request.user,
    )

    if request.method == "POST":
        form = ViewingEntryEditForm(request.POST, instance=entry)
        if form.is_valid():
            form.save()
            messages.success(request, "Zaktualizowano wpis seansu.")
            return redirect("kinomaniak:history")
    else:
        form = ViewingEntryEditForm(instance=entry)

    return render(request, "kinomaniak/entry_edit.html", {
        "entry": entry,
        "form": form,
    })


@login_required
@require_POST
def session_delete(request, pk):
    session = get_object_or_404(ViewingSession, pk=pk, user=request.user)
    session.delete()
    messages.success(request, "Usunięto seans.")
    return redirect("kinomaniak:history")


def about(request):
    return render(request, "kinomaniak/about.html")


@login_required
def statistics(request):
    entries = list(
        ViewingEntry.objects.filter(
            session__user=request.user,
            watched_minutes__isnull=False,
        ).select_related("session", "media", "episode")
    )

    daily_map = defaultdict(lambda: {"minutes": 0, "entries_count": 0, "episodes_count": 0})
    weekly_map = defaultdict(lambda: {"minutes": 0, "entries_count": 0})
    monthly_map = defaultdict(lambda: {"minutes": 0, "entries_count": 0})

    for entry in entries:
        dt = timezone.localtime(entry.session.watched_at)
        day = dt.date()
        week_start = day - timedelta(days=day.weekday())
        month_start = day.replace(day=1)
        mins = entry.watched_minutes or 0

        daily_map[day]["minutes"] += mins
        daily_map[day]["entries_count"] += 1
        if entry.episode_id:
            daily_map[day]["episodes_count"] += 1

        weekly_map[week_start]["minutes"] += mins
        weekly_map[week_start]["entries_count"] += 1

        monthly_map[month_start]["minutes"] += mins
        monthly_map[month_start]["entries_count"] += 1

    daily_all = [
        {"day": d, **vals}
        for d, vals in sorted(daily_map.items())
    ]

    weekly = [
        {
            "period": datetime.combine(w, datetime.min.time()),
            **vals,
            "hours": round(vals["minutes"] / 60, 1),
        }
        for w, vals in sorted(weekly_map.items(), reverse=True)[:12]
    ]

    monthly = [
        {
            "period": datetime.combine(m, datetime.min.time()),
            **vals,
            "hours": round(vals["minutes"] / 60, 1),
        }
        for m, vals in sorted(monthly_map.items(), reverse=True)[:12]
    ]

    today = timezone.localdate()
    session_minutes = sum((e.watched_minutes or 0) for e in entries)
    counted_session_ep_ids = {
        e.episode_id for e in entries if e.episode_id is not None
    }

    quick_watched = (
        WatchedEpisode.objects.filter(user=request.user)
        .exclude(episode_id__in=counted_session_ep_ids)
        .select_related("episode__season__media")
    )
    quick_minutes = sum(
        (
                w.episode.runtime_minutes
                or w.episode.season.media.default_episode_runtime_minutes
                or 0
        )
        for w in quick_watched
    )

    counted_session_movie_ids = {
        e.media_id
        for e in entries
        if e.media_id is not None and e.episode_id is None
    }

    quick_watched_movies = (
        WatchedMovie.objects.filter(user=request.user)
        .exclude(media_id__in=counted_session_movie_ids)
        .select_related("media")
    )
    quick_movie_minutes = sum(
        (wm.media.runtime_minutes or 0) for wm in quick_watched_movies
    )

    total_minutes = session_minutes + quick_minutes + quick_movie_minutes
    this_month_minutes = sum(
        (e.watched_minutes or 0)
        for e in entries
        if timezone.localtime(e.session.watched_at).year == today.year
        and timezone.localtime(e.session.watched_at).month == today.month
    )

    longest_day = max(daily_all, key=lambda item: item["minutes"], default=None)
    most_episodes_day = max(daily_all, key=lambda item: item["episodes_count"], default=None)

    longest_session = (
        ViewingSession.objects.filter(user=request.user)
        .annotate(
            total_minutes=Sum("entries__watched_minutes"),
            entries_count=Count("entries"),
        )
        .filter(total_minutes__isnull=False)
        .order_by("-total_minutes")
        .first()
    )

    daily_recent = [
        {**item, "hours": round(item["minutes"] / 60, 1)}
        for item in daily_all
        if item["day"] >= today - timedelta(days=29)
    ]


    total_hours = round(total_minutes / 60, 1)
    total_days = round(total_minutes / 1440, 1) if total_minutes >= 1440 else None

    month_hours = round(this_month_minutes / 60, 1)
    month_days = round(this_month_minutes / 1440, 1) if this_month_minutes >= 1440 else None

    longest_session_minutes = (
        longest_session.total_minutes
        if longest_session and longest_session.total_minutes is not None
        else None
    )
    longest_session_hours = (
        round(longest_session_minutes / 60, 1)
        if longest_session_minutes is not None
        else None
    )

    session_movie_ids = {
        e.media_id
        for e in entries
        if e.media_id is not None
           and e.episode_id is None
           and e.completed
           and e.media.media_type == Media.TYPE_MOVIE
    }
    quick_movie_ids = set(
        WatchedMovie.objects.filter(user=request.user).values_list("media_id", flat=True)
    )
    watched_movies_count = len(session_movie_ids | quick_movie_ids)

    session_tv_ids = {
        e.media_id
        for e in entries
        if e.media_id is not None
           and e.completed
           and e.media.media_type == Media.TYPE_TV
    }
    session_tv_ep_ids = {
        e.episode_id
        for e in entries
        if e.episode_id is not None and e.completed
    }
    quick_tv_rows = list(
        WatchedEpisode.objects.filter(user=request.user).values_list(
            "episode__season__media_id", "episode_id"
        )
    )
    quick_tv_ids = {m_id for m_id, _ in quick_tv_rows if m_id is not None}
    quick_tv_ep_ids = {ep_id for _, ep_id in quick_tv_rows if ep_id is not None}

    watched_shows_count = len(session_tv_ids | quick_tv_ids)
    watched_episodes_count = len(session_tv_ep_ids | quick_tv_ep_ids)

    return render(request, "kinomaniak/statistics.html", {
        "total_minutes": total_minutes,
        "total_hours": total_hours,
        "total_days": total_days,
        "this_month_minutes": this_month_minutes,
        "month_hours": month_hours,
        "month_days": month_days,
        "daily_recent": daily_recent,
        "weekly": weekly,
        "monthly": monthly,
        "longest_day": longest_day,
        "most_episodes_day": most_episodes_day,
        "longest_session": longest_session,
        "longest_session_minutes": longest_session_minutes,
        "longest_session_hours": longest_session_hours,
        "watched_movies_count": watched_movies_count,
        "watched_shows_count": watched_shows_count,
        "watched_episodes_count": watched_episodes_count,

    })


@login_required
def library_search_api(request):
    qs = Media.objects.filter(user=request.user).prefetch_related(
        "genres", "seasons__episodes"
    )

    status = request.GET.get("status", "").strip()
    if status in dict(Media.STATUS_CHOICES):
        qs = qs.filter(status=status)

    query = request.GET.get("q", "").strip()
    media_type = request.GET.get("type", "").strip()

    if query:
        qs = qs.filter(title__icontains=query)

    if media_type in (Media.TYPE_MOVIE, Media.TYPE_TV):
        qs = qs.filter(media_type=media_type)

    media_items = list(qs[:40])
    tv_ids = [m.pk for m in media_items if m.media_type == Media.TYPE_TV]

    watched_by_media = {}
    if tv_ids:
        rows = (
            ViewingEntry.objects.filter(
                session__user=request.user,
                media_id__in=tv_ids,
                episode__isnull=False,
                completed=True,
            )
            .values_list("media_id", "episode_id")
            .distinct()
        )
        for m_id, ep_id in rows:
            watched_by_media.setdefault(m_id, set()).add(ep_id)

        quick_rows = (
            WatchedEpisode.objects.filter(
                user=request.user,
                episode__season__media_id__in=tv_ids,
            )
            .values_list("episode__season__media_id", "episode_id")
            .distinct()
        )
        for m_id, ep_id in quick_rows:
            watched_by_media.setdefault(m_id, set()).add(ep_id)

    items = []
    for media in media_items:
        progress_count = None
        total_episodes = None
        progress_percent = None
        if media.media_type == Media.TYPE_TV:
            total_episodes = sum(s.episodes.count() for s in media.seasons.all())
            progress_count = len(watched_by_media.get(media.pk, set()))
            progress_percent = int(progress_count * 100 / total_episodes) if total_episodes else 0

        items.append({
            "id": media.pk,
            "title": media.title,
            "year": media.year,
            "media_type": media.media_type,
            "media_type_label": "Film" if media.media_type == Media.TYPE_MOVIE else "Serial",
            "status": media.status,
            "status_label": media.get_status_display(),
            "rating": media.personal_rating,
            "poster_url": (
                "https://image.tmdb.org/t/p/w342{}".format(media.poster_path)
                if media.poster_path else None
            ),
            "url": reverse("kinomaniak:media_detail", args=[media.pk]),
            "progress_count": progress_count,
            "total_episodes": total_episodes,
            "progress_percent": progress_percent,
        })

    return JsonResponse({"results": items})


@login_required
def tmdb_search_api(request):
    query = request.GET.get("q", "").strip()
    media_type = request.GET.get("type", "all").strip()
    if media_type not in ("all", "movie", "tv"):
        media_type = "all"

    if len(query) < 2:
        return JsonResponse({"results": [], "imported": [], "error": None})

    try:
        raw_results = search_tmdb(query, media_type)
    except TMDBError as exc:
        return JsonResponse({"results": [], "imported": [], "error": str(exc)}, status=400)

    imported_ids = [
        "{}:{}".format(m_type, t_id)
        for m_type, t_id in Media.objects.filter(user=request.user)
        .exclude(tmdb_id__isnull=True)
        .values_list("media_type", "tmdb_id")
    ]

    normalized = []
    for item in raw_results[:20]:
        m_type = item.get("media_type") or media_type
        t_id = item.get("id")
        title = item.get("title") or item.get("name") or ""
        year = item.get("year")
        if not year:
            raw_date = item.get("release_date") or item.get("first_air_date") or ""
            if len(raw_date) >= 4 and raw_date[:4].isdigit():
                year = int(raw_date[:4])
        poster_path = item.get("poster_path")
        normalized.append({
            "tmdb_id": t_id,
            "media_type": m_type,
            "media_type_label": "Film" if m_type == "movie" else "Serial",
            "title": title,
            "year": year,
            "overview": item.get("overview") or "",
            "vote_average": item.get("vote_average"),
            "poster_url": (
                "https://image.tmdb.org/t/p/w342{}".format(poster_path)
                if poster_path else None
            ),
            "is_imported": "{}:{}".format(m_type, t_id) in imported_ids,
        })

    return JsonResponse({
        "results": normalized,
        "csrf_token": get_token(request),
        "error": None,
    })


def _sync_media_status_on_watch(user, media):
    if media.media_type == Media.TYPE_MOVIE:
        if media.status != Media.STATUS_COMPLETED:
            media.status = Media.STATUS_COMPLETED
            media.save(update_fields=["status"])
        return

    # Dla serialu: pełny komplet odcinków -> Obejrzany, w trakcie -> W trakcie
    total_episodes = sum(season.episodes.count() for season in media.seasons.all())
    session_ep_ids = set(
        ViewingEntry.objects.filter(
            session__user=user,
            media=media,
            episode__isnull=False,
            completed=True,
        ).values_list("episode_id", flat=True).distinct()
    )
    quick_ep_ids = set(
        WatchedEpisode.objects.filter(
            user=user,
            episode__season__media=media,
        ).values_list("episode_id", flat=True)
    )
    watched_count = len(session_ep_ids | quick_ep_ids)

    if total_episodes > 0 and watched_count >= total_episodes:
        target_status = Media.STATUS_COMPLETED
    elif watched_count > 0 and media.status == Media.STATUS_WATCHLIST:
        target_status = Media.STATUS_WATCHING
    else:
        target_status = None

    if target_status and media.status != target_status:
        media.status = target_status
        media.save(update_fields=["status"])
