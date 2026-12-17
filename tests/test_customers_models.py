import pytest
from phonenumber_field.phonenumber import PhoneNumber

from customers.models import Customer, CustomerPhone

pytestmark = pytest.mark.django_db


def make_customer(
    name: str = "Bob",
    birth_day: int | None = None,
    birth_month: int | None = None,
    birth_year: int | None = None,
) -> Customer:
    return Customer.objects.create(
        name=name, birth_day=birth_day, birth_month=birth_month, birth_year=birth_year
    )


def make_phone_number(number: str = "5511987654321") -> PhoneNumber:
    return PhoneNumber.from_string(number)


def add_customer_phone(
    customer: Customer, number: PhoneNumber | None = None
) -> CustomerPhone:
    number = number or make_phone_number()
    return CustomerPhone.objects.create(
        customer=customer,
        number=number,
    )


def test_creating_customer_with_number_works() -> None:
    customer = make_customer()
    add_customer_phone(customer)

    assert customer.name == "Bob"
    assert customer.name_normalized == "bob"
    assert customer.phones.first().number == "5511987654321"

    customer.refresh_from_db()

    assert customer.name == "Bob"
    assert customer.name_normalized == "bob"
    assert customer.phones.first().number == "5511987654321"


def test_creating_customer_normalizes_name() -> None:
    customer = make_customer("José Maçiel Magalhães")

    assert customer.name_normalized == "jose maciel magalhaes"

    customer.refresh_from_db()
    assert customer.name_normalized == "jose maciel magalhaes"


def test_adding_two_phone_numbers_orders_them() -> None:
    customer = make_customer()
    first_number = "5511963258741"
    second_number = "5511987456321"
    phone_1 = make_phone_number(first_number)
    phone_2 = make_phone_number(second_number)

    assert customer.phones.count() == 0

    add_customer_phone(customer, phone_1)
    add_customer_phone(customer, phone_2)

    assert customer.phones.count() == 2
    assert customer.phones.all()[0].number == first_number
    assert customer.phones.all()[0].sort_order == 0
    assert customer.phones.all()[1].number == second_number
    assert customer.phones.all()[1].sort_order == 1

    customer.refresh_from_db()
    assert customer.phones.count() == 2
    assert customer.phones.all()[0].number == first_number
    assert customer.phones.all()[0].sort_order == 0
    assert customer.phones.all()[1].number == second_number
    assert customer.phones.all()[1].sort_order == 1
