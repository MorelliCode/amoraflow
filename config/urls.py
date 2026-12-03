"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

from django.conf import settings
from django.contrib import admin
from django.urls import include, path
from django.urls.resolvers import URLPattern, URLResolver
from django.views.generic import TemplateView

urlpatterns: list[URLPattern | URLResolver] = [
    path(route="admin/", view=admin.site.urls),
    path(route="pedidos/", view=include("orders.urls")),
    path(route="produtos/", view=include("products.urls")),
    path(route="clientes/", view=include("customers.urls")),
]

if settings.DEBUG:
    urlpatterns += [
        path(
            route="preview-base/", view=TemplateView.as_view(template_name="base.html")
        ),
        path(
            route="preview-list/",
            view=TemplateView.as_view(template_name="lists/_base.html"),
        ),
        path(
            route="preview-orders-list/",
            view=TemplateView.as_view(template_name="orders/list.html"),
        ),
    ]
