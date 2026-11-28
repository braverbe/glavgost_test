from django.contrib import admin
from django.http import HttpRequest

from apps.imports.models import ImportJob, ImportRowError


@admin.register(ImportJob)
class ImportJobAdmin(admin.ModelAdmin[ImportJob]):
    """Только просмотр: задачи создаются через API или `manage.py import_orders`."""

    list_display = (
        "original_file_name",
        "status",
        "error_policy",
        "total_rows",
        "imported_rows",
        "failed_rows",
        "skipped_rows",
        "attempts",
        "created_at",
        "finished_at",
    )
    list_filter = ("status", "error_policy")
    search_fields = ("original_file_name",)
    ordering = ("-created_at",)

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: ImportJob | None = None) -> bool:
        return False


@admin.register(ImportRowError)
class ImportRowErrorAdmin(admin.ModelAdmin[ImportRowError]):
    list_display = ("job", "row_number", "errors")
    list_select_related = ("job",)
    raw_id_fields = ("job",)
    ordering = ("job", "row_number")

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(
        self, request: HttpRequest, obj: ImportRowError | None = None
    ) -> bool:
        return False
