from decimal import Decimal

import pytest

from orders.models import Order, OrderItem, OrderPayment

pytestmark = pytest.mark.django_db


def make_order() -> Order:
    return Order.objects.create(
        customer_name="Ana",
        customer_phone="+5511987654321",
    )


def add_item(order: Order, unit_price: str, quantity: int = 1) -> OrderItem:
    return OrderItem.objects.create(
        order=order,
        type=OrderItem.Type.QUICK,
        name="Item",
        unit_price=Decimal(unit_price),
        quantity=quantity,
    )


def add_discount(
    order: Order, discount_type: Order.DiscountType, discount_value: str
) -> None:
    order.discount_type = discount_type
    order.discount_value = Decimal(discount_value)


def add_payment(
    order: Order, payment_type: OrderPayment.Method, amount: str
) -> OrderPayment:
    return OrderPayment.objects.create(
        order=order, method=payment_type, amount=Decimal(amount)
    )


def test_total_order_no_items_equals_zero() -> None:
    order = make_order()

    assert order.total == Decimal("0.00")

    order.refresh_from_db()
    assert order.total == Decimal("0.00")


def test_total_items_total_without_discount() -> None:
    order = make_order()
    add_item(order, "100.10", 2)

    assert order.total == Decimal("200.20")

    order.refresh_from_db()
    assert order.total == Decimal("200.20")


def test_items_total_with_ten_percent_discount() -> None:
    order = make_order()
    add_item(order, "100.00", 2)
    add_discount(order, Order.DiscountType.PERCENT, "10")
    order.save()

    assert order.total == Decimal("180.00")

    order.refresh_from_db()
    assert order.total == Decimal("180.00")


def test_items_total_with_ten_bucks_discount() -> None:
    order = make_order()
    add_item(order, "100.00", 2)
    add_discount(order, Order.DiscountType.AMOUNT, "10")
    order.save()

    assert order.total == Decimal("190.00")

    order.refresh_from_db()
    assert order.total == Decimal("190.00")


def test_discount_bigger_than_total_equals_zero() -> None:
    order = make_order()
    add_item(order, "100.00", 2)
    add_discount(order, Order.DiscountType.AMOUNT, "300")
    order.save()

    assert order.total == Decimal("0.00")

    order.refresh_from_db()
    assert order.total == Decimal("0.00")


def test_order_with_no_items_has_unpaid_payment_status() -> None:
    order = make_order()

    assert order.payment_status == Order.PaymentStatus.UNPAID

    order.refresh_from_db()
    assert order.payment_status == Order.PaymentStatus.UNPAID


def test_order_with_items_no_price_has_paid_payment_status() -> None:
    order = make_order()
    add_item(order, "0.00", 2)

    assert order.payment_status == Order.PaymentStatus.PAID

    order.refresh_from_db()
    assert order.payment_status == Order.PaymentStatus.PAID


def test_order_with_items_prices_without_payment_has_unpaid_payment_status() -> None:
    order = make_order()
    add_item(order, "10", 1)

    assert order.payment_status == Order.PaymentStatus.UNPAID

    order.refresh_from_db()
    assert order.payment_status == Order.PaymentStatus.UNPAID


def test_order_with_items_prices_with_partial_payment_has_partial_payment_status() -> (
    None
):
    order = make_order()
    add_item(order, "10.00", 1)
    add_payment(order, OrderPayment.Method.PIX, amount="5")
    order.save()

    assert order.payment_status == Order.PaymentStatus.PARTIAL

    order.refresh_from_db()
    assert order.payment_status == Order.PaymentStatus.PARTIAL


def test_order_with_items_prices_with_full_payment_has_paid_payment_status() -> None:
    order = make_order()
    add_item(order, "10", 2)
    add_payment(order, OrderPayment.Method.PIX, "20")
    order.save()

    assert order.payment_status == Order.PaymentStatus.PAID

    order.refresh_from_db()
    assert order.payment_status == Order.PaymentStatus.PAID


def test_discount_change_on_the_order_resyncs() -> None:
    order = make_order()
    add_item(order, "100", 2)
    add_discount(order, Order.DiscountType.PERCENT, "100")
    order.save()

    assert order.payment_status == Order.PaymentStatus.PAID
    assert order.total == 0

    order.refresh_from_db()
    assert order.total == 0
    assert order.payment_status == Order.PaymentStatus.PAID


def test_zero_total_order_that_takes_order_is_overpaid() -> None:
    order = make_order()
    add_item(order, "0.00", 1)
    add_payment(order, OrderPayment.Method.CASH, "50.00")

    assert order.payment_status == Order.PaymentStatus.OVERPAID

    order.refresh_from_db()
    assert order.payment_status == Order.PaymentStatus.OVERPAID


def test_overpaid_order_has_payment_status_overpaid() -> None:
    order = make_order()
    add_item(order, "10", 1)
    add_payment(order, OrderPayment.Method.CASH, "10")
    add_payment(order, OrderPayment.Method.CASH, "10")

    assert order.payment_status == Order.PaymentStatus.OVERPAID

    order.refresh_from_db()
    assert order.payment_status == Order.PaymentStatus.OVERPAID


def test_deleting_only_payment_returns_payment_status_unpaid() -> None:
    order = make_order()
    add_item(order, "10", 1)
    payment = add_payment(order, OrderPayment.Method.CASH, "10")

    assert order.payment_status == Order.PaymentStatus.PAID

    order.refresh_from_db()
    assert order.payment_status == Order.PaymentStatus.PAID

    payment.delete()

    assert order.payment_status == Order.PaymentStatus.UNPAID

    order.refresh_from_db()
    assert order.payment_status == Order.PaymentStatus.UNPAID


def test_deleting_only_item_sets_total_to_zero() -> None:
    order = make_order()
    item = add_item(order, "10", 1)

    assert order.total == Decimal(10)

    order.refresh_from_db()
    assert order.total == Decimal(10)

    item.delete()

    assert order.total == Decimal(0)

    order.refresh_from_db()
    assert order.total == Decimal(0)


def test_saving_with_update_fields_resyncs_order() -> None:
    order = make_order()
    item = add_item(order, "10", 1)

    item.quantity = 3
    item.save(update_fields=["quantity"])

    assert order.total == Decimal(30)

    order.refresh_from_db()
    assert order.total == Decimal(30)
