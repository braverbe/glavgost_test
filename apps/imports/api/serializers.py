from typing import Any

from rest_framework import serializers

from apps.imports.models import FILE_NAME_MAX_LENGTH, ImportJob, ImportRowError
from apps.imports.validators import validate_import_file


class ImportUploadSerializer(serializers.Serializer[None]):
    file = serializers.FileField(
        max_length=FILE_NAME_MAX_LENGTH,
        validators=[validate_import_file],
        help_text="Файл .xlsx с историей заказов (формат — docs/import.md).",
    )


class ImportJobSerializer(serializers.ModelSerializer[ImportJob]):
    class Meta:
        model = ImportJob
        fields = (
            "id",
            "status",
            "error_policy",
            "original_file_name",
            "total_rows",
            "imported_rows",
            "failed_rows",
            "skipped_rows",
            "error_message",
            "created_at",
            "started_at",
            "finished_at",
        )
        read_only_fields = fields


class ImportRowErrorSerializer(serializers.ModelSerializer[ImportRowError]):
    class Meta:
        model = ImportRowError
        fields = ("row_number", "errors")
        read_only_fields = fields

    def get_fields(self) -> dict[str, serializers.Field[Any, Any, Any, Any]]:
        # Поле объявляется здесь, а не атрибутом класса: имя `errors` занято свойством
        # Serializer.errors. Тип уточняется ради схемы OpenAPI.
        fields = super().get_fields()
        fields["errors"] = serializers.DictField(
            child=serializers.ListField(child=serializers.CharField()),
            read_only=True,
            help_text="Ошибки по полям: {поле: [сообщения]}.",
        )
        return fields
