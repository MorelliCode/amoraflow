from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import DecimalField, ExpressionWrapper, F, Q, Sum


class Order(models.Model):
    class Status(models.TextChoices):
        QUOTE = "quote", "Orçamento"
        SCHEDULED = "scheduled", "Agendado"
        IN_PRODUCTION = "in_production", "Em Produção"
        FINISHED = "finished", "Finalizado"
        DELIVERED = "delivered", "Entregue"
        CANCELLED = "cancelled", "Cancelado"

    class DeliveryType(models.TextChoices):
        PICKUP = "pickup", "Retirada"
        CUSTOMER = "customer", "Cliente"
        DELIVERY = "delivery", "Entrega"

    class DiscountType(models.TextChoices):
        PERCENT = "percent", "Porcentagem"
        AMOUNT = "amount", "Valor"

    class PaymentStatus(models.TextChoices):
        PAID = "paid", "Pago"
        UNPAID = "unpaid", "Não Pago"
        PARTIAL = "partial", "Parcial"
        OVERPAID = "overpaid", "Pago a mais"

    ACTIVE_STATUSES = frozenset(
        {Status.SCHEDULED, Status.IN_PRODUCTION, Status.FINISHED}
    )

    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.SCHEDULED
    )
    customer = models.ForeignKey(
        "customers.Customer",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="orders",
    )
    customer_name = models.CharField(max_length=120)
    customer_phone = models.CharField(max_length=32)
    total = models.DecimalField(
        max_digits=10, decimal_places=2, default=Decimal("0.00")
    )
    discount_type = models.CharField(
        max_length=10, choices=DiscountType.choices, null=True, blank=True
    )
    discount_value = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    payment_status = models.CharField(
        max_length=20,
        choices=PaymentStatus.choices,
        default=PaymentStatus.UNPAID,
        db_index=True,
    )
    delivery_type = models.CharField(
        max_length=20, choices=DeliveryType.choices, default=DeliveryType.PICKUP
    )
    delivery_address = models.TextField(blank=True)
    delivery_datetime = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="orders_created",
    )

    class Meta:
        ordering = ("-created_at",)
        constraints = (
            models.CheckConstraint(
                condition=Q(total__gte=0), name="order_total_non_negative"
            ),
            models.CheckConstraint(
                condition=(
                    Q(discount_type__isnull=True, discount_value__isnull=True)
                    | Q(discount_type__isnull=False, discount_value__isnull=False)
                ),
                name="order_discount_pair",
            ),
        )

    def __str__(self) -> str:
        return self.number or f"Order {self.pk}"

    def clean(self) -> None:
        if (
            self.delivery_type == self.DeliveryType.DELIVERY
            and not self.delivery_address
        ):
            raise ValidationError(
                {"delivery_address": "An address is required whe we deliver."}
            )

        if self.status in self.ACTIVE_STATUSES and not self.delivery_datetime:
            raise ValidationError(
                {"delivery_datetime": "An active order needs a delivery date."}
            )

    @property
    def number(self) -> str:
        return f"{self.pk:06d}" if self.pk else ""

    @property
    def paid_amount(self) -> Decimal:
        return self.payments.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")

    def items_total(self) -> Decimal:
        line = ExpressionWrapper(
            F("unit_price") * F("quantity"),
            output_field=DecimalField(max_digits=10, decimal_places=2),
        )
        return self.items.aggregate(t=Sum(line))["t"] or Decimal("0.00")

    def recalculate_total(self) -> Decimal:
        """
        Total owed: items total with discount applied, then persisted.
        """
        total = self.items_total()
        if self.discount_value is not None:
            if self.discount_type == self.DiscountType.PERCENT:
                total -= total * self.discount_value / 100
            elif self.discount_type == self.DiscountType.AMOUNT:
                total -= self.discount_value
        self.total = max(total, Decimal("0.00")).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        if self.pk:
            self.save(update_fields=["total"])
        return self.total

    def update_payment_status(self, save=True) -> None:
        # total 0 (a 100% discount or a comp) means nothing is owed: Paid.
        self.recalculate_total()
        if self.total == 0 and self.items.exists():
            new_status = self.PaymentStatus.PAID
        elif self.paid_amount == 0:
            new_status = self.PaymentStatus.UNPAID
        elif self.paid_amount < self.total:
            new_status = self.PaymentStatus.PARTIAL
        elif self.paid_amount == self.total:
            new_status = self.PaymentStatus.PAID
        else:
            new_status = self.PaymentStatus.OVERPAID

        if new_status != self.payment_status:
            self.payment_status = new_status
            if save:
                self.save(update_fields=["payment_status"])


class OrderItem(models.Model):
    class Type(models.TextChoices):
        CATALOG = "catalog", "Catálogo"
        QUICK = "quick", "Rápido"

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    type = models.CharField(max_length=10, choices=Type.choices)
    is_kit = models.BooleanField(default=False)
    product = models.ForeignKey(
        "products.Product",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="order_items",
    )
    name = models.CharField(max_length=200)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    quantity = models.PositiveSmallIntegerField(default=1)
    composition = models.JSONField(null=True, blank=True)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ("is_kit", "sort_order")
        constraints = (
            models.CheckConstraint(
                condition=Q(quantity__gte=1), name="orderitem_quantity"
            ),
            models.CheckConstraint(
                condition=Q(type="catalog", product__isnull=False) | Q(type="quick"),
                name="orderitem_catalog_needs_product",
            ),
        )

    def save(self, *args, **kwargs) -> None:
        super().save(*args, **kwargs)
        self.order.update_payment_status()

    def delete(self, *args, **kwargs):
        order = self.order
        result = super().delete(*args, **kwargs)
        order.update_payment_status()

        return result

    def __str__(self) -> str:
        return f"{self.name} x{self.quantity}"


class OrderPayment(models.Model):
    class Method(models.TextChoices):
        PIX = "pix", "Pix"
        CASH = "cash", "Dinheiro"
        CREDIT_CARD = "credit_card", "Cartão de Crédito"
        DEBIT_CARD = "debit_card", "Cartão de Débito"
        BANK_TRANSFER = "bank_transfer", "Transferência Bancária"
        OTHER = "other", "Outro"

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="payments")
    method = models.CharField(max_length=20, choices=Method.choices, default=Method.PIX)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = (
            models.CheckConstraint(
                condition=Q(amount__gt=0), name="orderpayment_amount_positive"
            ),
        )

    def save(self, *args, **kwargs) -> None:
        super().save(*args, **kwargs)
        self.order.recalculate_total()
        self.order.update_payment_status()

    def delete(self, *args, **kwargs):
        order = self.order
        result = super().delete(*args, **kwargs)
        order.update_payment_status()

        return result

    def __str__(self) -> str:
        return f"{self.get_method_display()} {self.amount}"


class OrderImage(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="images")
    img_file = models.ImageField(upload_to="orders/%Y/%m")
    thumbnail = models.ImageField(
        upload_to="orders/%Y/%m/thumbs", null=True, blank=True
    )
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ("sort_order",)

    def save(self, *args: Any, **kwargs: Any) -> None:
        super().save(*args, **kwargs)
        if self.img_file:
            self._build_thumbnail()

    def _build_thumbnail(self) -> None:
        import io

        from django.core.files.base import ContentFile
        from PIL import Image

        with Image.open(self.img_file) as image:
            image.thumbnail((400, 400))
            buffer = io.BytesIO()
            image.save(buffer, format="WEBP", quality=80)
        stem = (self.img_file.name or "").rsplit("/", 1)[-1].rsplit(".", 1)[0]
        name = f"{stem}_thumb.webp"
        self.thumbnail.save(name, ContentFile(buffer.getvalue()), save=False)
        type(self).objects.filter(pk=self.pk).update(thumbnail=self.thumbnail.name)

    def __str__(self) -> str:
        return f"{self.order} / {self.img_file.name}"
