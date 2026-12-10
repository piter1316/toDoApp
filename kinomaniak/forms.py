from django import forms
from django.utils import timezone

from .models import Media, Episode, ViewingEntry


class EpisodeChoiceField(forms.ModelMultipleChoiceField):
    def label_from_instance(self, obj):
        base = "S{:02d}E{:02d}".format(obj.season.season_number, obj.episode_number)
        if obj.name:
            return "{} — {}".format(base, obj.name)
        return base


class MediaPersonalForm(forms.ModelForm):
    class Meta:
        model = Media
        fields = ["status", "personal_rating", "notes"]
        widgets = {
            "status": forms.Select(attrs={"class": "form-control"}),
            "personal_rating": forms.NumberInput(
                attrs={"class": "form-control", "min": 1, "max": 10}
            ),
            "notes": forms.Textarea(
                attrs={"class": "form-control", "rows": 3}
            ),
        }


class ViewingSessionForm(forms.Form):
    watched_at = forms.DateTimeField(
        label="Data i godzina",
        input_formats=["%Y-%m-%dT%H:%M"],
        widget=forms.DateTimeInput(
            format="%Y-%m-%dT%H:%M",
            attrs={"type": "datetime-local", "class": "form-control"}
        )
    )
    note = forms.CharField(
        label="Notatka",
        required=False,
        widget=forms.Textarea(
            attrs={"class": "form-control", "rows": 2}
        )
    )
    watched_minutes = forms.IntegerField(
        label="Czas oglądania (minuty)",
        required=False,
        min_value=1,
        widget=forms.NumberInput(
            attrs={"class": "form-control", "min": 1}
        )
    )
    episodes = EpisodeChoiceField(
        label="Obejrzane odcinki",
        queryset=Episode.objects.none(),
        required=True,
        widget=forms.CheckboxSelectMultiple()
    )

    def __init__(self, media, *args, **kwargs):
        super(ViewingSessionForm, self).__init__(*args, **kwargs)
        self.target_media = media

        self.fields["watched_at"].initial = timezone.localtime(
            timezone.now()
        ).strftime("%Y-%m-%dT%H:%M")

        if media.media_type == Media.TYPE_MOVIE:
            self.fields.pop("episodes")
        else:
            self.fields.pop("watched_minutes")
            self.fields["episodes"].queryset = (
                Episode.objects.filter(season__media=media)
                .select_related("season")
                .order_by("season__season_number", "episode_number")
            )


class ViewingEntryEditForm(forms.ModelForm):
    class Meta:
        model = ViewingEntry
        fields = ["watched_minutes", "completed", "note"]
        widgets = {
            "watched_minutes": forms.NumberInput(
                attrs={"class": "form-control", "min": 1}
            ),
            "completed": forms.CheckboxInput(
                attrs={"class": "form-check-input"}
            ),
            "note": forms.Textarea(
                attrs={"class": "form-control", "rows": 2}
            ),
        }