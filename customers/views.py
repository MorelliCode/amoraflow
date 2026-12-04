from django.http import HttpRequest
from django.http.response import HttpResponse
from django.shortcuts import render


def list_customers(request: HttpRequest) -> HttpResponse:
    empty_state = {
        "icon": "user-plus",
        "title": "Nenhum cliente encontrado",
        "text": "Não existem clientes ainda...",
        "action": None,
    }
    context = {
        "page_title": "Clientes",
        "back_url": "",
        "items": None,
        "filtered": False,
        "filter_form": None,
        "ordering_form": None,
        "empty_state": empty_state,
    }

    return render(request, "lists/_base.html", context)
