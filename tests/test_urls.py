import pytest
from django.urls import reverse


@pytest.mark.parametrize(
    "name,path",
    [
        ("orders_list", "/pedidos/"),
        ("products_list", "/produtos/"),
        ("customers_list", "/clientes/"),
    ],
)
def test_list_route_name_resolves(name, path):
    assert reverse(name) == path
