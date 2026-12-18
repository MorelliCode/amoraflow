from decimal import Decimal

import pytest
from django.db import IntegrityError

from products.models import FixedComponent, KitGroup, KitOption, Product

pytestmark = pytest.mark.django_db


def create_standalone_product(
    name: str | None = None,
    final_price: Decimal | None = None,
) -> Product:
    name = name or "Test Standalone"
    type = Product.Type.STANDALONE
    final_price = final_price or Decimal("10.00")

    return Product.objects.create(name=name, type=type, final_price=final_price)


def create_kit_product(
    final_price: Decimal,
    name: str | None = None,
) -> Product:
    name = name or "Test Kit"
    type = Product.Type.KIT

    return Product.objects.create(name=name, type=type, final_price=final_price)


def create_kitgroup(
    kit: Product,
    name: str | None = None,
    min_units: int = 1,
    max_units: int = 1,
    sort_order: int = 0,
) -> KitGroup:
    name = name or "Test KitGroup"

    return KitGroup.objects.create(
        name=name,
        kit=kit,
        min_units=min_units,
        max_units=max_units,
        sort_order=sort_order,
    )


def create_kitoption(
    group: KitGroup, product: Product, sort_order: int = 0
) -> KitOption:
    return KitOption.objects.create(
        group=group,
        product=product,
        sort_order=sort_order,
    )


def add_fixedcomponent(
    kit: Product,
    product: Product,
    quantity: int = 1,
    sort_order: int = 0,
) -> FixedComponent:
    # if kit.type != Product.Type.KIT:
    #     raise ValueError("argument 'kit' must be a product of type 'kit'")
    # if product.type != Product.Type.STANDALONE:
    #     raise ValueError("argument 'product' must be a product of type 'standalone'")

    return FixedComponent.objects.create(
        kit=kit,
        product=product,
        quantity=quantity,
        sort_order=sort_order,
    )


def assemble_kit_only_fixedcomponents(number_of_components: int = 1) -> Product:
    kit_product = create_kit_product(Decimal(number_of_components * 10))

    for n in range(number_of_components):
        standalone_product = create_standalone_product(
            f"Test Standalone {n}", Decimal(10)
        )
        add_fixedcomponent(kit_product, standalone_product, sort_order=n)

    return kit_product


def assemble_kit_one_kitgroup_with_one_kitoption() -> Product:
    standalone_product = create_standalone_product()
    kit_product = create_kit_product(Decimal("10.00"))
    kit_group = create_kitgroup(kit_product)
    create_kitoption(kit_group, standalone_product, 0)

    return kit_product


def test_creating_standalone_product_ok() -> None:
    product = create_standalone_product()

    assert product.name == "Test Standalone"
    assert product.type == Product.Type.STANDALONE
    assert product.final_price == Decimal("10.00")

    product.refresh_from_db()
    assert product.name == "Test Standalone"
    assert product.type == Product.Type.STANDALONE
    assert product.final_price == Decimal("10.00")


def test_creating_empty_kit_product_ok() -> None:
    kit_product = create_kit_product(Decimal("50.00"))

    assert kit_product.name == "Test Kit"
    assert kit_product.type == Product.Type.KIT
    assert kit_product.final_price == Decimal("50.00")

    kit_product.refresh_from_db()
    assert kit_product.name == "Test Kit"
    assert kit_product.type == Product.Type.KIT
    assert kit_product.final_price == Decimal("50.00")


def test_creating_kit_with_three_fixedcomponents_ok() -> None:
    kit = assemble_kit_only_fixedcomponents(3)

    kit.refresh_from_db()
    assert kit.fixed_components.count() == 3
    for n, fc in enumerate(kit.fixed_components.all()):
        assert f"Test Standalone {n}" in fc.product.name
        assert fc.product.final_price == Decimal("10.00")


def test_creating_kit_with_one_kitgroup_and_one_kitoption() -> None:
    kit = assemble_kit_one_kitgroup_with_one_kitoption()

    kit.refresh_from_db()
    kit_group = kit.kit_groups.first()

    assert kit_group.name == "Test KitGroup"
    assert kit_group.min_units == 1
    assert kit_group.max_units == 1
    assert kit_group.sort_order == 0

    kit_option = kit_group.options.first()

    assert kit_option.product.type == Product.Type.STANDALONE
    assert kit_option.product.final_price == Decimal(10)


def test_kit_cannot_contain_itself_as_fixedcomponent_raises_integrityerror() -> None:
    kit_product = create_kit_product(Decimal(10))

    with pytest.raises(IntegrityError):
        add_fixedcomponent(kit_product, kit_product)


def test_kit_cannot_contain_itself_as_kitoption_raises_integrityerror() -> None:
    kit_product = create_kit_product(Decimal(10))
    kit_group = create_kitgroup(kit_product)

    with pytest.raises(IntegrityError):
        create_kitoption(kit_group, kit_product)
