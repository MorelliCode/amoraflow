from django.shortcuts import render


def list_products(request):
    empty_state = {
        "icon": "box-open",
        "title": "Nenhum produto encontrado",
        "text": "Não existem produtos ainda...",
        "action": None,
    }
    context = {
        "page_title": "Produtos",
        "back_url": "",
        "items": None,
        "filtered": False,
        "filter_form": None,
        "ordering_form": None,
        "empty_state": empty_state,
    }

    return render(request, "lists/_base.html", context)
