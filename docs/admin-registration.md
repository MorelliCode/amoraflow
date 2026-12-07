# Registering the models in the admin

A step-by-step guide for the eight models in `customers`, `products` and
`orders`. Read it once, then work the steps in order and tick the box at the end
of each one.

**Time:** 60 to 90 minutes, most of it the orders file.
**Files you touch:** three `admin.py` files, plus four lines in `config/urls.py`.

---

## Before you start: two things must be true

1. **The models must import.** `uv run manage.py check` must print
   `System check identified no issues`. If it raises `NameError`, stop and fix
   that first — the admin imports every model, so a broken model means every
   admin page 500s.
2. **The tables must exist.** `uv run manage.py makemigrations customers products
   orders` then `uv run manage.py migrate`. Registration itself needs no
   migration; the pages need the tables, or they crash on the first query.

Neither of those is admin work. Do them first, or you will debug the wrong file.

---

## The one rule: one `admin.py` per app

Django finds admin files by walking `INSTALLED_APPS` and importing `<app>.admin`
(`django/contrib/admin/__init__.py:55`). `config` is not an installed app, so a
`config/admin.py` is a file nobody imports — models registered there simply do
not appear.

So: `customers/admin.py`, `products/admin.py`, `orders/admin.py`. Three files,
each small, each owned by the app beside it. `accounts/admin.py` is already the
pattern; follow it.

`config/` keeps admin *chrome* — the site header and title — in Step 5.

---

## Step 1 — customers (`customers/admin.py`)

Two models: `Customer` and `CustomerPhone`. Phones are edited on the customer
page, so they go in an inline.

```python
from django.contrib import admin

from .models import Customer, CustomerPhone


class CustomerPhoneInline(admin.TabularInline):
    model = CustomerPhone
    extra = 1


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ("name", "first_phone", "created_at")
    search_fields = ("name", "name_normalized")
    readonly_fields = ("name_normalized", "created_at")
    inlines = (CustomerPhoneInline,)

    @admin.display(description="Telefone")
    def first_phone(self, obj: Customer) -> str:
        phone = obj.phones.first()
        return str(phone) if phone else "—"
```

What each line buys you:

- `@admin.register(Customer)` — the decorator form of `admin.site.register`.
  Prefer it: the model sits in the same block as its config, and you cannot
  forget the second argument.
- `list_display` — the columns of the list page. Without it you get one column,
  `__str__`, which is a name with no context.
- `search_fields` — the search box at the top. `name_normalized` is worth
  including: it is the searchable form, so `jose` matches `José`.
- `readonly_fields` — `name_normalized` is filled by `save()`; letting someone
  type it breaks the uniqueness rule. `created_at` is `auto_now_add` and cannot
  be edited anyway, but showing it is useful.
- `inlines` — `CustomerPhone` rows edited on the same page, so one Save button
  covers both.

`first_phone` is a method on the admin, not the model, because it exists only
for display. `@admin.display(description=...)` sets the column header.

**Tick when:** `/admin/customers/customer/` lists rows and the change page shows
a phone row.

---

## Step 2 — products (`products/admin.py`)

Four models: `Tag`, `Product`, `KitGroup`, `KitOption`, `FixedComponent`. A kit's
parts hang off the product; a kit group's options hang off the group.

```python
from django.contrib import admin

from .models import FixedComponent, KitGroup, KitOption, Product, Tag


class KitGroupInline(admin.TabularInline):
    model = KitGroup
    extra = 1


class FixedComponentInline(admin.TabularInline):
    model = FixedComponent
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
```

Three things here are not obvious, and all three are traps:

1. **`KitOptionInline` goes on `KitGroupAdmin`, not on `ProductAdmin`.** Django
   core has no nested inlines: you cannot show options *inside* a group *inside*
   a product. Editing options on the group's own page is the built-in answer.
   The alternative is the `django-nested-admin` dependency — do not add it for
   one screen.
2. **`filter_horizontal = ("tags",)`** gives a two-pane widget instead of a
   multi-select. It is the difference between picking tags and hunting them with
   Ctrl+click. It needs no configuration on `TagAdmin`.
3. **`autocomplete_fields = ("product",)`** turns each product picker into a
   search box. It requires `search_fields` on the *target* admin — `ProductAdmin`
   has it above. Without it Django raises `admin.E039` at startup, which is a
   good error but only if you know what it means.

`KitGroupAdmin.list_filter = ("kit",)` is there because a group list is useless
without seeing which kit each group belongs to.

**Tick when:** `/admin/products/product/` shows tag checkboxes on two panes, and a
kit product shows group rows and fixed-component rows.

---

## Step 3 — orders (`orders/admin.py`)

The big one: `Order`, `OrderItem`, `OrderPayment`, `OrderImage`.

```python
from django.contrib import admin

from .models import Order, OrderImage, OrderItem, OrderPayment


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 1
    autocomplete_fields = ("product",)


class OrderPaymentInline(admin.TabularInline):
    model = OrderPayment
    extra = 0


class OrderImageInline(admin.TabularInline):
    model = OrderImage
    extra = 0
    readonly_fields = ("thumbnail",)


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        "number",
        "customer_name",
        "status",
        "total",
        "payment_status",
        "delivery_datetime",
    )
    list_filter = ("status", "delivery_type", "created_at")
    search_fields = ("customer_name", "customer_phone", "customer__name")
    autocomplete_fields = ("customer",)
    readonly_fields = ("number", "total", "created_at", "created_by")
    date_hierarchy = "created_at"
    inlines = (OrderItemInline, OrderPaymentInline, OrderImageInline)

    def save_model(
        self, request: HttpRequest, obj: Order, form: Any, change: bool
    ) -> None:
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)

    def save_related(
        self, request: HttpRequest, form: Any, formsets: Any, change: bool
    ) -> None:
        super().save_related(request, form, formsets, change)
        form.instance.recalculate_total()
```

Imports for those four annotations: `from typing import Any` and
`from django.http import HttpRequest`. This project runs mypy in `strict`, so a
bare `def save_model(self, request, obj, form, change)` is an error, not a style
choice. Annotate them as written above.

Why the last two methods exist — this is the part to understand, not to copy
blindly:

- **`total` is readonly.** `Order.recalculate_total()` owns that number. If the
  admin let a person type a total, it would disagree with the sum of the items
  the moment someone edits a line.
- **`save_model`** runs before the inlines. So it can set `created_by` but it
  cannot compute a total, because the items do not exist yet.
- **`save_related`** runs *after* the inlines are saved. That is the only place
  where the items are both present and persisted, so it is the only correct
  place to call `recalculate_total()`. Miss it and every admin-created order
  shows a total of 0.00 while its items add up to hundreds.

`search_fields` includes `customer__name` so a phone search or a customer name
both work. `date_hierarchy` puts a date drill-down at the top of the list — free,
and useful for a shop that takes orders every day.

**Tick when:** an order created in the admin shows a total that matches its
items, and `created_by` names you.

---

## Step 4 — check the labels

Every `__str__` you wrote is now the label in every dropdown and every breadcrumb.
If a dropdown shows `KitOption object (3)`, the fix is a `__str__` on the model,
not an admin setting.

**Tick when:** every select box in the admin shows readable words.

---

## Step 5 — site chrome (`config/urls.py`)

Four lines, once, for the whole admin. Not model registration — this is the
project's own admin module.

```python
from django.conf import settings
from django.contrib import admin

admin.site.site_header = "AmoraFlow"
admin.site.site_title = "AmoraFlow"
admin.site.index_title = "Operação"
```

**Tick when:** `/admin/` says AmoraFlow instead of "Django administration".

---

## Traps worth knowing before you find them the hard way

1. **A model registered twice is not an error until it is.** Two
   `@admin.register(Order)` in two files raises `AlreadyRegistered` at startup.
   One file per model, no exceptions.
2. **`min_num` on an inline renders a row but does not validate it.** The admin
   passes `min_num` to the formset but leaves `validate_min` off
   (`django/contrib/admin/options.py:2773`, `django/forms/models.py:1328`), so an
   admin page with `min_num = 1` still saves a customer with no phones. If you
   want the admin to enforce it:

   ```python
   from typing import Any

   from django.forms.models import BaseInlineFormSet

   class MinOneFormSet(BaseInlineFormSet):
       def __init__(self, *args: Any, **kwargs: Any) -> None:
           kwargs["validate_min"] = True
           super().__init__(*args, **kwargs)

   class CustomerPhoneInline(admin.TabularInline):
       model = CustomerPhone
       formset = MinOneFormSet
       min_num = 1
       extra = 0
   ```

3. **Searching across a reverse relation can repeat rows.** `phones__number` in
   `search_fields` returns a customer once per matching phone. Harmless for a
   name search; surprising if you add it later.
4. **The admin is a form.** So `full_clean()` runs, and every rule in your
   models' `clean()` fires on Save — delivery address, delivery date, kit cycles.
   That is why the business rules do not need a second copy here.
5. **A superuser in the admin can break any rule you enforce in a form.** The
   admin is a back office for fixing data, never the primary surface of the app.

---

## Done when

- [ ] `uv run manage.py check` prints no errors.
- [ ] `/admin/` lists Customers, Orders and Products, with readable labels.
- [ ] A customer can be created with a phone on the same page.
- [ ] A kit product shows its groups and fixed components.
- [ ] An order created with two items shows the correct `total`.
- [ ] A payment row and an image row can be added on the order page.

Then run `uv run ruff check .` and `uv run mypy .` — the admin files get the
same type checking as everything else, and `def save_model(self, request, obj,
form, change)` with no annotations will be flagged in a strict project.
