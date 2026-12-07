from typing import Any

from django.contrib import admin
from django.http.request import HttpRequest

from orders.models import Order, OrderImage, OrderItem, OrderPayment


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 1
    autocomplete_fields = ("product",)


class OrderPaymentInline(admin.TabularInline):
    model = OrderPayment
    extra = 0


class OrderImageInline(admin.TabularInline):
    model = OrderImage
    extra = 0
    readonly_fields = ("thumbnail",)


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        "number",
        "customer_name",
        "status",
        "total",
        "payment_status",
        "delivery_datetime",
    )
    list_filter = ("status", "delivery_type", "created_at")
    search_fields = ("customer_name", "customer_phone", "customer__name")
    autocomplete_fields = ("customer",)
    readonly_fields = ("number", "total", "created_at", "created_by")
    date_hierarchy = "created_at"
    inlines = (OrderItemInline, OrderPaymentInline, OrderImageInline)

    def save_model(
        self, request: HttpRequest, obj: Order, form: Any, change: bool
    ) -> None:
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)

    def save_related(
        self, request: HttpRequest, form: Any, formsets: Any, change: bool
    ) -> None:
        super().save_related(request, form, formsets, change)
        form.instance.recalculate_total()
