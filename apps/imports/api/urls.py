from django.urls import re_path
from rest_framework.routers import SimpleRouter

from apps.imports.api.views import ImportJobViewSet, ImportRowErrorListView

router = SimpleRouter()
router.register("imports", ImportJobViewSet, basename="import-job")

urlpatterns = [
    *router.urls,
    re_path(
        r"^imports/(?P<job_pk>[^/.]+)/errors/$",
        ImportRowErrorListView.as_view(),
        name="import-job-errors",
    ),
]
