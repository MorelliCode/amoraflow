# Create your models here.

from decimal import Decimal
from itertools import product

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
        # A kit with components cannot become standalone.
        if self.pk and self.type == self.Type.STANDALONE and self._has_components():
            raise ValidationError(
                {"type": "A kit with components cannot become standalone."}
            )
        # "kit has at least one component" is enforced by the kit form/service:
        # components are saved after the product row, so a just-created kit has
        # none yet at clean() time.

    def _has_components(self) -> bool:
        return (
            KitGroup.objects.filter(kit_id=self.pk).exists()
            or FixedComponent.objects.filter(kit_id=self.pk).exists()
        )

    def reaches(self, target: "Product") -> bool:
        """
        True if `target` appears anywhere in this product's kit composition.

        Used by the child models to refuse a kit that contains itself.
        """
        if not self.pk:
            return False

        target_id = target.pk
        visited: set[int] = set()
        stack: list[int] = [self.pk]
        while stack:
            node = stack.pop()
            if node in visited:
                continue
            visited.add(node)
            children = list(
                KitOption.objects.filter(group__kit_id=node).values_list(
                    "product_id", flat=True
                )
            ) + list(
                FixedComponent.objects.filter(kit_id=node).values_list(
                    "product_id", flat=True
                )
            )

            for child in children:
                if child == target_id:
                    return True
                if child not in visited:
                    stack.append(child)
        return False

    def kit_using(self) -> models.QuerySet["Product"]:
        """
        Kits where this product appears as a fixed component or a group option.
        """
        ids = set(
            FixedComponent.objects.filter(product_id=self.pk).values_list(
                "kit_id", flat=True
            )
        ) | set(
            KitOption.objects.filter(product_id=self.pk).values_list(
                "group__kit_id", flat=True
            )
        )
        return Product.objects.filter(pk__in=ids)

    @property
    def price_band(self) -> tuple[Decimal, Decimal]:
        """
        Estimated price range. Reference only; the sale uses final_price.
        """
        if self.type != self.Type.KIT:
            return self.final_price, self.final_price

        fixed = sum(
            (
                fc.product.final_price * fc.quantity
                for fc in self.fixed_components.all()
            ),
            Decimal("0.00"),
        )
        low = high = fixed
        for group in self.kit_groups.prefetch_related("options__product"):
            prices = [o.product.final_price for o in group.options.all()]
            if prices:
                avg = sum(prices, Decimal("0.00")) / len(prices)
                low += avg * group.min_units
                high += avg * group.max_units
        return low, high


class KitGroup(models.Model):
    kit = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="kit_groups"
    )
    name = models.CharField(max_length=120)
    min_units = models.PositiveSmallIntegerField(default=1)
    max_units = models.PositiveSmallIntegerField(default=1)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ("sort_order", "pk")
        constraints = (
            models.CheckConstraint(
                condition=Q(min_units__gte=1), name="kitgroup_min_units"
            ),
            models.CheckConstraint(
                condition=Q(min_units__lte=models.F("max_units")),
                name="kitgroup_min_le_max",
            ),
        )

    def clean(self) -> None:
        if self.kit.type != Product.Type.KIT:
            raise ValidationError({"kit": "Only a kit can hold components."})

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
        ordering = ("sort_order", "pk")
        constraints = (
            models.UniqueConstraint(
                fields=("group", "product"), name="kitoption_unique_group_product"
            ),
        )

    def clean(self) -> None:
        if self.product_id and self.group_id:
            kit = self.group.kit
            if self.product_id == kit.pk or self.product.reaches(kit):
                raise ValidationError({"product": "A kit cannot contain itself"})

    def __str__(self) -> str:
        return f"{self.group.kit.name} / {self.group.name} / {self.product.name}"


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
        ordering = ("sort_order", "pk")
        constraints = (
            models.CheckConstraint(
                condition=Q(quantity__gte=1), name="fixedcomponent_quantity"
            ),
            models.CheckConstraint(
                condition=~Q(product=models.F("kit")), name="fixedcomponent_not_self"
            ),
            models.UniqueConstraint(
                fields=("kit", "product"), name="fixedcomponent_unique_kit_product"
            ),
        )

    def clean(self) -> None:
        if self.product_id and self.kit_id:
            if self.kit.type != Product.Type.KIT:
                raise ValidationError({"kit": "Only a kit can hold components."})
            if self.product_id == self.kit_id or self.product.reaches(self.kit):
                raise ValidationError({"kit": "A kit cannot contain itself."})

        if (self.product_id and self.kit_id) and (
            self.product_id == self.kit_id or self.product.reaches(self.kit)
        ):
            raise ValidationError({"product": "A kit cannot contain itself."})

    def __str__(self) -> str:
        return f"{self.kit.name} / {self.product.name} x{self.quantity}"
