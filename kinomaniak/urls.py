from django.urls import path

from . import views

app_name = "kinomaniak"

urlpatterns = [
    path("", views.home, name="home"),
    path("biblioteka/", views.library, name="library"),
    path("do-obejrzenia/", views.watchlist, name="watchlist"),
    path("w-trakcie/", views.watching, name="watching"),
    path("tytul/<int:pk>/", views.media_detail, name="media_detail"),

    path("tmdb/szukaj/", views.tmdb_search_view, name="tmdb_search"),
    path("tmdb/import/", views.tmdb_import_view, name="tmdb_import"),

    path("seans/dodaj/<int:media_id>/", views.session_add, name="session_add"),
    path("historia/", views.history, name="history"),
    path(
        "historia/pozycja/<int:pk>/edytuj/",
        views.entry_edit,
        name="entry_edit"
    ),
    path(
        "historia/seans/<int:pk>/usun/",
        views.session_delete,
        name="session_delete"
    ),
    path("obejrzane/", views.completed, name="completed"),
    path("statystyki/", views.statistics, name="statistics"),
    path("o-projekcie/", views.about, name="about"),
    path("api/biblioteka/szukaj/", views.library_search_api, name="api_library_search"),
    path("api/tmdb/szukaj/", views.tmdb_search_api, name="api_tmdb_search"),
]
