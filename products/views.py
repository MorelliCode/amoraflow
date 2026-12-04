from django.http import HttpRequest
from django.http.response import HttpResponse
from django.shortcuts import render


def list_products(request: HttpRequest) -> HttpResponse:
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
