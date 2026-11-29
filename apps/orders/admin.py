from django.contrib import admin

from apps.orders.models import Order, OrderItem


class OrderItemInline(admin.TabularInline[OrderItem, Order]):
    model = OrderItem
    extra = 0
    raw_id_fields = ("product",)
    readonly_fields = ("total_price",)


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin[Order]):
    list_display = ("id", "number", "customer", "status", "ordered_at")
    list_select_related = ("customer",)
    list_filter = ("status",)
    search_fields = ("number", "customer__external_id", "customer__name")
    date_hierarchy = "ordered_at"
    raw_id_fields = ("customer",)  # покупателей могут быть сотни тысяч: без select на всю таблицу
    inlines = (OrderItemInline,)
    ordering = ("-ordered_at",)
