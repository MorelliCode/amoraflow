import pytest
from django.test import Client

LIST_SCREENS = [
    ("/produtos/", "Produtos", "Nenhum produto encontrado"),
    ("/clientes/", "Clientes", "Nenhum cliente encontrado"),
    ("/pedidos/", "Pedidos", "Nenhum pedido encontrado"),
]


@pytest.mark.parametrize("url,title,empty", LIST_SCREENS)
def test_list_screen_render_empty_state(
    client: Client, url: str, title: str, empty: str
) -> None:
    response = client.get(url)
    body = response.content.decode()
    assert response.status_code == 200
    assert f"<title>{title} | AmoraFlow</title>" in body
    assert empty in body
