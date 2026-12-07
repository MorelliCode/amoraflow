# Models branch — Part 4 to-do

Nine things to settle **before the first `migrate`** on `customers`, `products` and `orders`.
Every one is cheap now and expensive after the tables exist.

Source: review of `wip/add-models` (commits `59ed0b5`, `5ae55e4`).

Not in this doc: the three boot blockers (`discount_value`, `quatity`,
`min_units_lte`) and the five mypy warnings. Those are mechanical and tracked
separately — fix them first, or `manage.py check` keeps failing and none of the
`makemigrations` commands below will run.

---

## Checklist

- [ ] 1. `Order.total` — decide what it means and who recomputes it  (DECIDE first)
- [ ] 2. `Order.status` default — `QUOTE`, not `SCHEDULED`  (1 line)
- [ ] 3. `OrderItem` — a `CATALOG` row must have a product  (2 min)
- [ ] 4. `CustomerPhone` — enforce "at least one phone" + no duplicate numbers
- [ ] 5. `Customer.name_normalized` — turn the IntegrityError into a field error
- [ ] 6. `OrderImage` thumbnail — crashes on transparent PNG  (10 min)
- [ ] 7. `Order.Meta.ordering` — 1 line, otherwise rows come back unordered
- [ ] 8. `__str__` on `KitOption`, `FixedComponent`, `OrderImage`  (3 lines)
- [ ] 9. Register the eight new models in admin, generate migrations, add model tests

Rough total: **half a day**, of which two items (1 and 5) are decisions rather
than typing.

---

## 1. `Order.total` — DECIDE

`orders/models.py:43` (field), `orders/models.py:104` (`payment_status`)

**The problem.** `total` defaults to `0.00` and nothing ever writes it. Items
carry `unit_price` and `quantity`; payments carry `amount`; `payment_status`
compares paid against `total`. Since `total` never moves, an order with items
reads "paid" (because `total == 0` short-circuits to paid at line 106).

**Decide two things, write the answers in the docstring:**

1. Is `total` the amount *after* the discount, or is it a subtotal with the
   discount applied later?
2. Who recomputes it — a service function that saves items, or a `save()`
   override on `Order`? Prefer the service: `save()` gets called from the admin
   too, where the items are not yet saved.

**Suggested shape, assuming total = items minus discount:**

```python
from django.db.models import DecimalField, ExpressionWrapper, F

    def items_total(self) -> Decimal:
        wrapped = ExpressionWrapper(
            F("unit_price") * F("quantity"),
            output_field=DecimalField(max_digits=10, decimal_places=2),
        )
        return self.items.aggregate(t=Sum(wrapped))["t"] or Decimal("0.00")
```

The `ExpressionWrapper` is not decoration: multiplying two `F` objects on
decimal columns leaves Django guessing the output type, and the aggregate then
comes back as a float or raises.

**Time.** 30 minutes including the decision. Both answers are yours, not mine.

---

## 2. `Order.status` default → `QUOTE`

`orders/models.py:31` (default) vs `orders/models.py:90` (`clean`)

**The problem.** Status defaults to `SCHEDULED`, and `clean()` demands a
`delivery_datetime` for every active status. A brand-new order therefore fails
validation until someone picks a delivery date — on the "new order" screen.

**Fix:**

```python
status = models.CharField(
    max_length=20, choices=Status.choices, default=Status.QUOTE
)
```

Scheduling then sets both the status and the date together.

**Time.** 1 minute.

---

## 3. A `CATALOG` item must have a product

`orders/models.py:124`

**The problem.** `type` is `CATALOG` or `QUICK`, but nothing ties a catalog row
to a `products.Product`. A `CATALOG` item with `product=None` is a row with no
origin — the snapshot is all you have left, and no report can trace it.

**Fix — add to `OrderItem.Meta.constraints`:**

```python
models.CheckConstraint(
    condition=Q(type="catalog", product__isnull=False) | Q(type="quick"),
    name="orderitem_catalog_needs_product",
),
```

**Time.** 2 minutes.

---

## 4. `CustomerPhone`: "at least one" is only a comment

`customers/models.py:54` (the comment), `customers/models.py:55` (the model)

**Two problems.**

- The comment says every customer must have at least one phone number. Nothing
  enforces it — no `clean()` on `Customer`, no service, no form.
- Nothing stops the same number being attached twice to one customer.

**Fix the duplicate now** (schema, cheap):

```python
class Meta:
    ordering = ("sort_order",)
    constraints = (
        models.UniqueConstraint(
            fields=("customer", "number"), name="customerphone_unique_number"
        ),
    )
```

**Fix the "at least one" in the service**, not in `Customer.clean()`: phones are
saved after the customer row, so at `clean()` time a new customer has none yet.
One function that creates a customer with its first phone, called by the form and
by any import:

```python
def create_customer(*, name: str, phone: str) -> Customer:
    customer = Customer.objects.create(name=name)
    CustomerPhone.objects.create(customer=customer, number=phone)
    return customer
```

**Time.** 20 minutes with the service; the constraint alone is 2.

---

## 5. Duplicate names crash instead of validating — DECIDE

`customers/models.py:11`

**The problem.** `name_normalized` is unique, so a second customer named "José"
raises `IntegrityError` — a 500, not "a customer called José already exists".

**Decide the policy first:** are two customers with the same name allowed?

- **No** → catch it where the form is (a `ModelForm.clean_name` that queries
  `name_normalized`), and show the collision. Keep the DB constraint as the
  backstop.
- **Yes** → the unique index is wrong and has to go, replaced by a plain index
  for search.

Do not ship the `IntegrityError` as-is; it is indistinguishable from a bug.

**Time.** 10 minutes once you have picked, and there are no forms in the repo yet
— so this one can honestly wait until the first customer form exists. Write the
decision in this file when you make it.

---

## 6. `OrderImage` thumbnail crashes on transparent PNG

`orders/models.py:192-205`

**The problem.** `image.save(buffer, format="JPEG")` raises
`OSError: cannot write mode RGBA as JPEG` for any PNG with an alpha channel —
which is exactly what a screenshot or a logo will be. The open file handle is
also never closed.

**Fix, inside `_build_thumbnail`:**

```python
with Image.open(self.img_file) as image:
    fmt = image.format or "JPEG"
    if fmt == "JPEG" and image.mode != "RGB":
        image = image.convert("RGB")
    image.thumbnail((400, 400))
    buffer = io.BytesIO()
    image.save(buffer, format=fmt)
```

`thumbnail()` mutates in place, so the `with` block must wrap the save too, not
just the open.

**Time.** 10 minutes, plus one test with an RGBA PNG.

---

## 7. `Order` has no `Meta.ordering`

`orders/models.py:64`

**The problem.** The other models declare `ordering`; `Order` does not. The
`/pedidos/` list gets rows in whatever order PostgreSQL returns them, which
changes with planner whims and reorders after a `Vacuum`.

**Fix, in `Order.Meta`:**

```python
ordering = ("-created_at",)
```

**Time.** 1 minute.

---

## 8. Three models print as `<object (3)>`

`products/models.py:158` (`KitOption`), `products/models.py:182`
(`FixedComponent`), `orders/models.py:176` (`OrderImage`)

The admin, the debugger and every error message will show the boring version.

```python
# KitOption
def __str__(self) -> str:
    return f"{self.group.kit.name} / {self.group.name} / {self.product.name}"

# FixedComponent
def __str__(self) -> str:
    return f"{self.kit.name} / {self.product.name} x{self.quantity}"

# OrderImage
def __str__(self) -> str:
    return f"{self.order} / {self.img_file.name}"
```

**Time.** 3 minutes.

---

## 9. Admin, migrations, tests

**Admin.** All three `admin.py` files still say `# Register your models here.`
The README calls the admin the day-one scaffold, so register all eight models
with `list_display` and `search_fields`. Note it cannot enforce your business
rules — a superuser edits any field — so it is never the primary surface.

**Migrations.** After items 1-8 are in:

```bash
uv run manage.py makemigrations customers products orders
uv run manage.py migrate
```

**Tests.** Eleven tests pass today and none of them touch these models, which is
why the branch's real defects survived. Four cheap ones close that gap:

1. A constraint that must fail (e.g. `OrderPayment` with `amount=0` raises).
2. `Customer.save()` round-trip: does a saved customer have a `pk` and a
   normalized name? (This single test would have caught the missing
   `super().save()`.)
3. A kit that contains itself is refused by `KitOption.clean()`.
4. `Customer._normalize("  José  ")` returns `"jose"`.

**Time.** 1 hour, most of it the admin.

---

## Order to work in

1. Items 2, 3, 7, 8 — pure typing, 10 minutes, no decisions.
2. Item 6 — the thumbnail crash, 10 minutes plus a test.
3. Items 1 and 5 — the two decisions. Nothing below works until `total` means
   something.
4. Item 4 — phone constraint, then the service when the customer form exists.
5. Item 9 — migrations last, always.
