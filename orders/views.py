from django.shortcuts import render


def list_orders(request):
    empty_state = {
        "icon": "clipboard-list",
        "title": "Nenhum pedido encontrado",
        "text": "Não existem pedidos ainda...",
        "action": None,
    }
    context = {
        "page_title": "Pedidos",
        "back_url": "",
        "items": None,
        "filtered": False,
        "filter_form": None,
        "ordering_form": None,
        "empty_state": empty_state,
    }

    return render(request, "orders/list.html", context)
