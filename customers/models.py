import unicodedata
from typing import Any

from django.db import models
from django.db.models import Q
from phonenumber_field.modelfields import PhoneNumberField


class Customer(models.Model):
    name = models.CharField(max_length=120)
    # lowercase, accent-stripped, whitespace-collapsed; filled in save()
    name_normalized = models.CharField(max_length=120, unique=True, editable=False)

    birth_day = models.PositiveSmallIntegerField(null=True, blank=True)
    birth_month = models.PositiveSmallIntegerField(null=True, blank=True)
    birth_year = models.PositiveSmallIntegerField(null=True, blank=True)

    notes = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = (
            models.CheckConstraint(
                condition=Q(birth_day__isnull=True)
                | (Q(birth_day__gte=1) & Q(birth_day__lte=31)),
                name="customer_birth_day_range",
            ),
            models.CheckConstraint(
                condition=Q(birth_month__isnull=True)
                | (Q(birth_month__gte=1) & Q(birth_month__lte=12)),
                name="customer_birth_month_range",
            ),
            models.CheckConstraint(
                condition=(Q(birth_day__isnull=True) & Q(birth_month__isnull=True))
                | (Q(birth_day__isnull=False) & Q(birth_month__isnull=False)),
                name="customer_birth_day_month_together",
            ),
        )

    def __str__(self) -> str:
        return self.name

    @staticmethod
    def _normalize(value: str) -> str:
        decomposed = unicodedata.normalize("NFKD", value)
        stripped = "".join(c for c in decomposed if not unicodedata.combining(c))

        return " ".join(stripped.lower().split())

    def save(self, *args: Any, **kwargs: Any) -> None:
        self.name_normalized = self._normalize(self.name)
        update_fields = kwargs.get("update_fields")
        if update_fields is not None:
            kwargs["update_fields"] = {*update_fields, "name_normalized"}
        super().save(*args, **kwargs)


# all customers must have at least one phone number
class CustomerPhone(models.Model):
    customer = models.ForeignKey(
        Customer, on_delete=models.CASCADE, related_name="phones"
    )
    number = PhoneNumberField(max_length=32)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ("sort_order",)
        constraints = (
            models.UniqueConstraint(
                fields=("customer", "number"), name="customerphone_unique_number"
            ),
        )

    def __str__(self) -> str:
        return str(self.number)

    def save(self, *args: Any, **kwargs: Any) -> None:
        phone_entries_count: int = self.customer.phones.count()
        if phone_entries_count > 0:
            self.sort_order = phone_entries_count
        super().save(*args, **kwargs)
