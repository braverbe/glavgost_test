from django.urls import path

from apps.analytics.api.views import (
    CategoriesReportView,
    RevenueByPeriodView,
    SalesSummaryView,
    TopProductsView,
)

urlpatterns = [
    path("analytics/summary/", SalesSummaryView.as_view(), name="analytics-summary"),
    path("analytics/top-products/", TopProductsView.as_view(), name="analytics-top-products"),
    path("analytics/categories/", CategoriesReportView.as_view(), name="analytics-categories"),
    path(
        "analytics/revenue-by-period/",
        RevenueByPeriodView.as_view(),
        name="analytics-revenue-by-period",
    ),
]
