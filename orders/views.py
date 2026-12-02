from django.shortcuts import render


def list_orders():
    empty_state = {
        "icon": "clipboard-list",
        "title": "Nenhum pedido encontrado",
        "text": "Não existem pedidos ainda...",
        "action": None,
    }
    context = {
        "page_title": "Pedidos",
        "back_url": None,
        "items": None,
        "filtered": False,
        "filter_form": None,
        "ordering_form": None,
        "empty_state": empty_state,
    }

    return render()
