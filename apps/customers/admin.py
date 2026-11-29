from django.contrib import admin

from apps.customers.models import Customer


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin[Customer]):
    list_display = ("id", "external_id", "name", "email", "city")
    list_filter = ("city",)
    search_fields = ("external_id", "name", "email")
    ordering = ("name",)
