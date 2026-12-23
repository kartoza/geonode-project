import io
import tempfile

from django import forms
from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.core.management import CommandError, call_command
from django.template.response import TemplateResponse
from django.urls import path
from django.utils.html import format_html

from .models import Emergency, MapFile, MapSeries, MapVersion


class MapFileInline(admin.TabularInline):
    model = MapFile
    extra = 0
    fields = ("order", "role", "label", "filename", "is_primary", "size", "file")
    readonly_fields = ("size",)


class MapVersionInline(admin.TabularInline):
    model = MapVersion
    extra = 0
    fields = ("version", "is_latest", "record", "product_type", "map_created", "source", "loaded_by", "loaded_at")
    readonly_fields = ("record", "is_latest", "loaded_by", "loaded_at")
    show_change_link = True

    @admin.display(description="GeoNode record")
    def record(self, obj):
        return format_html('<a href="/catalogue/#/document/{}">{}</a>', obj.resource_id, obj.resource.title)


class CkanEventsForm(forms.Form):
    file = forms.FileField(label="CKAN event list (JSON)", widget=forms.FileInput(attrs={"accept": ".json,application/json"}))


@admin.register(Emergency)
class EmergencyAdmin(admin.ModelAdmin):
    list_display = ("code", "title", "hazard", "glide", "is_current", "short_label")
    list_editable = ("is_current", "short_label")
    search_fields = ("code", "title", "glide")
    list_filter = ("hazard",)
    filter_horizontal = ("countries",)
    change_list_template = "admin/mapaction/emergency/change_list.html"

    def get_urls(self):
        return [path("update-ckan-events/", self.admin_site.admin_view(self.update_ckan_events),
                     name="mapaction_emergency_update_ckan_events")] + super().get_urls()

    def changelist_view(self, request, extra_context=None):
        return super().changelist_view(request, {**(extra_context or {}), "can_update": self.has_change_permission(request)})

    def update_ckan_events(self, request):
        if not self.has_change_permission(request):
            raise PermissionDenied
        form = CkanEventsForm(request.POST or None, request.FILES or None)
        report, applied = "", "apply" in request.POST
        if request.method == "POST" and form.is_valid():
            out = io.StringIO()
            with tempfile.NamedTemporaryFile(suffix=".json") as f:
                for chunk in form.cleaned_data["file"].chunks():
                    f.write(chunk)
                f.flush()
                try:
                    call_command("mapaction_fix_emergencies", f.name, apply=applied, stdout=out)
                    report = out.getvalue()
                except CommandError as e:
                    form.add_error("file", str(e))
        *lines, summary = report.splitlines() or [""]
        return TemplateResponse(request, "admin/mapaction/emergency/update_ckan_events.html", {
            **self.admin_site.each_context(request), "opts": self.model._meta, "title": "Update CKAN events",
            "form": form, "lines": lines, "summary": summary, "applied": applied})


@admin.register(MapSeries)
class MapSeriesAdmin(admin.ModelAdmin):
    list_display = ("map_number", "emergency", "version_count")
    search_fields = ("map_number", "emergency__code", "emergency__title")
    inlines = [MapVersionInline]

    @admin.display(description="Versions")
    def version_count(self, obj):
        return obj.versions.count()


@admin.register(MapVersion)
class MapVersionAdmin(admin.ModelAdmin):
    list_display = ("__str__", "is_latest", "product_type", "map_created", "source", "loaded_by", "loaded_at")
    list_filter = ("is_latest", "product_type", "source")
    search_fields = ("series__map_number", "series__emergency__code", "resource__title", "source_id")
    readonly_fields = ("loaded_by", "loaded_at")
    inlines = [MapFileInline]
