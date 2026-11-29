"""Корневая маршрутизация. Все API-ресурсы живут под версионированным префиксом `/api/v1/`."""

from django.contrib import admin
from django.urls import URLPattern, URLResolver, include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

api_v1_patterns: list[URLPattern | URLResolver] = [
    path("", include("apps.imports.api.urls")),
    path("", include("apps.orders.api.urls")),
    path("", include("apps.catalog.api.urls")),
    path("", include("apps.customers.api.urls")),
    path("", include("apps.analytics.api.urls")),
]

urlpatterns = [
    path("admin/", admin.site.urls),
    path("health/", include("apps.common.urls")),
    path("api/v1/", include((api_v1_patterns, "api"), namespace="v1")),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
]
