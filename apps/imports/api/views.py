from typing import Any

from django.db.models import QuerySet
from drf_spectacular.utils import OpenApiResponse, extend_schema, extend_schema_view
from rest_framework import generics, mixins, status, viewsets
from rest_framework.parsers import MultiPartParser
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.reverse import reverse
from rest_framework.throttling import BaseThrottle

from apps.imports import selectors
from apps.imports.api.serializers import (
    ImportJobSerializer,
    ImportRowErrorSerializer,
    ImportUploadSerializer,
)
from apps.imports.api.throttles import ImportUploadThrottle
from apps.imports.models import ImportJob, ImportRowError
from apps.imports.services import submit_import_job


@extend_schema_view(
    list=extend_schema(summary="Список задач импорта (новые сначала)"),
    retrieve=extend_schema(summary="Статус задачи импорта"),
)
@extend_schema(tags=["imports"])
class ImportJobViewSet(
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet[ImportJob],
):
    serializer_class = ImportJobSerializer
    parser_classes = (MultiPartParser,)
    ordering_fields = ("created_at",)
    ordering = ("-created_at",)

    def get_queryset(self) -> QuerySet[ImportJob]:
        return selectors.import_job_list()

    def get_throttles(self) -> list[BaseThrottle]:
        """Лимит частоты — только на загрузку: чтение статусов не ограничивается."""
        return [ImportUploadThrottle()] if self.action == "create" else []

    @extend_schema(
        summary="Загрузить файл для импорта",
        description="Файл проверяется и ставится в очередь; обработка идёт в фоне. "
        "Статус — по ссылке из заголовка `Location`.",
        request=ImportUploadSerializer,
        responses={status.HTTP_202_ACCEPTED: ImportJobSerializer},
    )
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        upload = ImportUploadSerializer(data=request.data)
        upload.is_valid(raise_exception=True)
        file = upload.validated_data["file"]

        job = submit_import_job(file=file, file_name=file.name)

        location = reverse("v1:import-job-detail", kwargs={"pk": job.pk}, request=request)
        return Response(
            ImportJobSerializer(job).data,
            status=status.HTTP_202_ACCEPTED,
            headers={"Location": location},
        )


@extend_schema(
    tags=["imports"],
    summary="Ошибки строк задачи импорта",
    responses={
        200: ImportRowErrorSerializer(many=True),
        404: OpenApiResponse(description="Нет задачи"),
    },
)
class ImportRowErrorListView(generics.ListAPIView[ImportRowError]):
    serializer_class = ImportRowErrorSerializer
    filter_backends = ()  # порядок фиксирован: по номеру строки

    def get_queryset(self) -> QuerySet[ImportRowError]:
        if getattr(self, "swagger_fake_view", False):  # генерация OpenAPI-схемы
            return ImportRowError.objects.none()
        job = generics.get_object_or_404(selectors.import_job_list(), pk=self.kwargs["job_pk"])
        return selectors.row_error_list(job_id=job.pk)
