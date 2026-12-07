from django.contrib import admin

from products.models import FixedComponent, KitGroup, KitOption, Product, Tag


class KitGroupInline(admin.TabularInline):
    model = KitGroup
    extra = 1


class FixedComponentInline(admin.TabularInline):
    model = FixedComponent
    fk_name = "kit"
    extra = 1
    autocomplete_fields = ("product",)


class KitOptionInline(admin.TabularInline):
    model = KitOption
    extra = 1
    autocomplete_fields = ("product",)


@admin.register(Tag)
class TagAdmin(admin.ModelAdmin):
    list_display = ("name",)
    search_fields = ("name",)


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("name", "type", "final_price", "created_at")
    list_filter = ("type", "tags")
    search_fields = ("name",)
    filter_horizontal = ("tags",)
    readonly_fields = ("created_at",)
    inlines = (KitGroupInline, FixedComponentInline)


@admin.register(KitGroup)
class KitGroupAdmin(admin.ModelAdmin):
    list_display = ("name", "kit", "min_units", "max_units")
    list_filter = ("kit",)
    inlines = (KitOptionInline,)
