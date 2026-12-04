# Create your models here.

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q


class Tag(models.Model):
    name = models.CharField(max_length=60, unique=True)

    def __str__(self) -> str:
        return self.name


class Product(models.Model):
    class Type(models.TextChoices):
        STANDALONE = "standalone", "Avulso"
        KIT = "kit", "Kit"

    name = models.CharField(max_length=120)
    type = models.CharField(
        max_length=20, choices=Type.choices, default=Type.STANDALONE
    )
    final_price = models.DecimalField(max_digits=10, decimal_places=2)
    image = models.ImageField(upload_to="products/%Y/%m/", null=True, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    tags = models.ManyToManyField(Tag, blank=True, related_name="products")

    class Meta:
        constraints = (
            models.CheckConstraint(
                condition=Q(type__in=["standalone", "kit"]),
                name="product_type_valid",
            ),
        )

    def __str__(self) -> str:
        return self.name

    def clean(self) -> None:
        if self.pk and self.type == self.Type.STANDALONE and self._has_components():
            raise ValidationError(
                {"type": "A kit with components cannot become standalone."}
            )
        # "kit has at least one component" is enforced by the kit form/service:
        # components are saved after the product row, so a just-created kit has
        # none yet at clean() time.

    def _has_components(self):
        return KitGroup.objects.filter(kit_id=self.pk).exists()


class KitGroup(models.Model):
    kit = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="Kit_groups"
    )
    name = models.CharField(max_length=120)
    min_units = models.PositiveSmallIntegerField(default=1)
    max_units = models.PositiveSmallIntegerField(default=1)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ("sort_order",)
        constraints = (
            models.CheckConstraint(
                condition=Q(min_units__gte=1), name="kitgroup_min_units"
            ),
            models.CheckConstraint(
                condition=Q(min_units_lte=models.F("max_units")),
                name="kitgroup_min_le_max",
            ),
        )

    def __str__(self) -> str:
        return f"{self.kit.name} / {self.name}"


class KitOption(models.Model):
    group = models.ForeignKey(
        KitGroup, on_delete=models.CASCADE, related_name="options"
    )
    product = models.ForeignKey(
        Product, on_delete=models.RESTRICT, related_name="kit_options"
    )
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ("sort_order",)
        constraints = (
            models.UniqueConstraint(
                fields=("group", "product"), name="kitoption_unique_group_product"
            ),
        )

    def clean(self):
        if self.product_id and self.group_id:
            kit = self.group.kit
            if self.product_id == kit.pk or self.product.reaches(kit):
                raise ValidationError({"product": "A kit cannot contain itself"})


class FixedComponent(models.Model):
    kit = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="fixed_components"
    )
    product = models.ForeignKey(
        Product, on_delete=models.RESTRICT, related_name="used_in_fixed"
    )
    quantity = models.PositiveSmallIntegerField(default=1)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ("sort_order",)
        constraints = (
            models.CheckConstraint(
                condition=Q(quantity__gte=1), name="fixedcomponent_quantity"
            ),
        )

    def clean(self):
        if self.product_id and self.kit_id:  # noqa: SIM102
            if self.product_id == self.kit_id or self.product.reaches(self.kit):
                raise ValidationError({"product": "A kit cannot contain itself."})
