from decimal import Decimal

import pytest

from orders.models import Order, OrderItem

pytestmark = pytest.mark.django_db


def make_order(**kwargs: object) -> Order:
    return Order.objects.create(customer_name="Ana", customer_phone="+5511987654321")


def add_item(order: Order, unit_price: str, quantity: int = 1) -> None:
    OrderItem.objects.create(
        order=order,
        type=OrderItem.Type.QUICK,
        name="Item",
        unit_price=Decimal(unit_price),
        quantity=quantity,
    )


def add_discount(
    order: Order, discount_type: Order.DiscountType, discount_value: int
) -> None:
    order.discount_type = discount_type
    order.discount_value = discount_value


def test_total_order_no_items_equals_zero() -> None:
    order = make_order()

    assert order.recalculate_total() == Decimal("0.00")

    order.refresh_from_db()
    assert order.total == Decimal("0.00")


def test_total_items_total_without_discount() -> None:
    order = make_order()
    add_item(order, "100.10", 2)

    assert order.recalculate_total() == Decimal("200.20")

    order.refresh_from_db()
    assert order.total == Decimal("200.20")


def test_items_total_with_ten_percent_discount() -> None:
    order = make_order()
    add_item(order, "100.00", 2)
    add_discount(order, Order.DiscountType.PERCENT, 10)

    assert order.recalculate_total() == Decimal("180.00")

    order.refresh_from_db()
    assert order.total == Decimal("180.00")


def test_items_total_with_ten_bucks_discount() -> None:
    order = make_order()
    add_item(order, "100.00", 2)
    add_discount(order, Order.DiscountType.AMOUNT, 10)

    assert order.recalculate_total() == Decimal("190.00")

    order.refresh_from_db()
    assert order.total == Decimal("190.00")


def test_discount_bigger_than_total_equals_zero() -> None:
    order = make_order()
    add_item(order, "100.00", 2)
    add_discount(order, Order.DiscountType.AMOUNT, 300)

    assert order.recalculate_total() == Decimal("0.00")

    order.refresh_from_db()
    assert order.total == Decimal("0.00")
