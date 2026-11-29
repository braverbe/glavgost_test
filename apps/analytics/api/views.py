from drf_spectacular.utils import extend_schema
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.analytics import selectors
from apps.analytics.api.serializers import (
    CategoriesReportSerializer,
    RevenueByPeriodParamsSerializer,
    RevenueByPeriodReportSerializer,
    SalesFilterParamsSerializer,
    SalesSummarySerializer,
    TopProductsParamsSerializer,
    TopProductsReportSerializer,
)


def validated[P: SalesFilterParamsSerializer](params_class: type[P], request: Request) -> P:
    """Валидирует query-параметры отчёта; невалидные — 400 в общем формате ошибок."""
    params = params_class(data=request.query_params)
    params.is_valid(raise_exception=True)
    return params


@extend_schema(tags=["analytics"])
class SalesSummaryView(APIView):
    @extend_schema(
        summary="Сводка: выручка, заказы, средний чек",
        parameters=[SalesFilterParamsSerializer],
        responses=SalesSummarySerializer,
    )
    def get(self, request: Request) -> Response:
        params = validated(SalesFilterParamsSerializer, request)
        summary = selectors.get_sales_summary(params.to_filter())
        return Response(SalesSummarySerializer(summary).data)


@extend_schema(tags=["analytics"])
class TopProductsView(APIView):
    @extend_schema(
        summary="Топ товаров по выручке или количеству",
        parameters=[TopProductsParamsSerializer],
        responses=TopProductsReportSerializer,
    )
    def get(self, request: Request) -> Response:
        params = validated(TopProductsParamsSerializer, request)
        products = selectors.get_top_products(
            params.to_filter(),
            limit=params.validated_data["limit"],
            order_by=selectors.TopProductsMetric(params.validated_data["order_by"]),
        )
        return Response(TopProductsReportSerializer({"results": products}).data)


@extend_schema(tags=["analytics"])
class CategoriesReportView(APIView):
    @extend_schema(
        summary="Отчёт по категориям",
        parameters=[SalesFilterParamsSerializer],
        responses=CategoriesReportSerializer,
    )
    def get(self, request: Request) -> Response:
        params = validated(SalesFilterParamsSerializer, request)
        categories = selectors.get_sales_by_category(params.to_filter())
        return Response(CategoriesReportSerializer({"results": categories}).data)


@extend_schema(tags=["analytics"])
class RevenueByPeriodView(APIView):
    @extend_schema(
        summary="Выручка по периодам",
        parameters=[RevenueByPeriodParamsSerializer],
        responses=RevenueByPeriodReportSerializer,
    )
    def get(self, request: Request) -> Response:
        params = validated(RevenueByPeriodParamsSerializer, request)
        periods = selectors.get_revenue_by_period(
            params.to_filter(),
            granularity=selectors.Granularity(params.validated_data["granularity"]),
        )
        return Response(RevenueByPeriodReportSerializer({"results": periods}).data)
