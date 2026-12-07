# Models branch — Part 4: decisions and to-do

Nine schema and business-rule questions from the review of `wip/add-models`
(commits `59ed0b5`, `5ae55e4`). **All nine now have a decision.** Four need code,
two are one-liners, three are process.

Fix these before the first `migrate` on `customers`, `products` and `orders`.
Every item is cheap now and expensive once the tables hold data.

## Status

| # | Item | Decision | Work left |
|---|------|----------|-----------|
| 1 | `Order.total` | Total is the amount **after** the discount | 2 methods + the missing `discount_value` field |
| 2 | `Order.status` default | Stays `SCHEDULED`; date checked at form level | None — `clean()` already does it |
| 3 | `CATALOG` item needs a product | Yes | 1 constraint |
| 4 | "At least one phone" | Option 2: form-level formset, no model rule | 1 formset later |
| 5 | Duplicate customer names | Not allowed; keep the unique index | 1 form check later |
| 6 | Image format | Original untouched, WebP thumbnail | 1 method |
| 7 | `Order` row ordering | Newest first | 1 line |
| 8 | `__str__` on three models | Yes | 3 methods |
| 9 | Admin, migrations, tests | Yes | 1 hour |

Not in this doc: the three boot blockers and the five mypy warnings. They are
mechanical and tracked separately. Until they are fixed, `manage.py check` fails
and no `makemigrations` command below will run.

The three blockers, for the record:

1. `orders/models.py:71` — `discount_value` referenced by a constraint, never declared.
2. `orders/models.py:143` — `Q(quatity__gte=1)`, a typo for `quantity`.
3. `products/models.py:149` — `Q(min_units_lte=...)`, a lookup written as a field name.

Item 1 makes blocker 1 load-bearing: the total is computed from the discount, so
the field must exist before the total can mean anything.

---

## 1. `Order.total` — total is after the discount

`orders/models.py:43` (field), `orders/models.py:100-115` (`paid_amount`,
`payment_status`), `orders/models.py:46` (discount fields)

**Decided.** `total` is the amount the customer owes, discount included.
`payment_status` then compares payments against the right number.

**Add the field** (this also fixes blocker 1):

```python
    discount_value = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
```

**Add two methods to `Order`, above `payment_status`:**

```python
    def items_total(self) -> Decimal:
        line = ExpressionWrapper(
            F("unit_price") * F("quantity"),
            output_field=DecimalField(max_digits=10, decimal_places=2),
        )
        return self.items.aggregate(t=Sum(line))["t"] or Decimal("0.00")

    def recalculate_total(self) -> Decimal:
        """Total owed: items total with the discount applied, then persisted."""
        total = self.items_total()
        if self.discount_value is not None:
            if self.discount_type == self.DiscountType.PERCENT:
                total -= total * self.discount_value / 100
            elif self.discount_type == self.DiscountType.AMOUNT:
                total -= self.discount_value
        self.total = max(total, Decimal("0.00")).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        if self.pk:
            self.save(update_fields=["total"])
        return self.total
```

Imports: `ROUND_HALF_UP` from `decimal`; `DecimalField`, `ExpressionWrapper`, `F`
from `django.db.models`.

**Two details that are not decoration:**

- `ExpressionWrapper` — multiplying two `F` objects over decimal columns leaves
  Django guessing the output type; the aggregate then returns a float or raises.
- `ROUND_HALF_UP` — `quantize()` defaults to banker's rounding, so 10.005 becomes
  10.00. Money rounds half up.

**Who calls it:** the service that saves items, payments and discounts. Not
`save()`: the admin saves the order before its items exist, so `save()` would
compute zero every time.

**Time.** 30 minutes including the five tests listed in item 9.

---

## 2. `Order.status` default — stays `SCHEDULED`

`orders/models.py:31` (default), `orders/models.py:90` (`clean`)

**Decided.** Keep `SCHEDULED` as the default; the delivery date is validated at
form level.

**No code change.** `Order.clean()` already holds that rule, and a `ModelForm`
calls `full_clean()`, which runs `clean()`. So every form — and the admin, which
is form-driven too — gets the check. A second copy in the form would give you two
rules to keep in sync.

**Known limit, worth one comment.** `clean()` does not run on `save()`. Writes
that skip `full_clean()` — `bulk_create`, shell scripts, imports — can create an
active order with no delivery date. The service that creates orders must call
`full_clean()` before saving.

**Time.** None.

---

## 3. A `CATALOG` item must have a product

`orders/models.py:124` (`type`), `orders/models.py:139` (`Meta`)

**Decided.** Yes.

Nothing currently ties a catalog row to a `products.Product`. A `CATALOG` item
with `product=None` is a row with no origin, and no report can trace it back.

```python
            models.CheckConstraint(
                condition=Q(type="catalog", product__isnull=False) | Q(type="quick"),
                name="orderitem_catalog_needs_product",
            ),
```

**Time.** 2 minutes.

---

## 4. "At least one phone" — form-level, option 2

`customers/models.py:54` (the claim), `customers/models.py:55` (`CustomerPhone`)

**Decided.** Keep `CustomerPhone` as the only phone table. Enforce "at least
one" with an inline formset, not the model.

**Why the model cannot hold this rule** — three facts:

1. `clean()` runs inside `full_clean()`, before the INSERT. A brand-new customer
   has zero phones at that instant, so a `Customer.clean()` demanding
   `self.phones.exists()` makes customer creation impossible.
2. A phone cannot be saved first. Django refuses an unsaved parent
   (`django/db/models/base.py:1295`: "prohibited to prevent data loss due to
   unsaved related object"), and Postgres checks the FK at INSERT. Parent-first is
   forced, so a zero-phone window always exists.
3. That window is inside your own transaction, so the invariant is about
   *committed* state — the one thing `clean()` never sees. A CHECK constraint
   cannot help either: CHECK cannot aggregate, so "count of children > 0" is not
   expressible.

**The form, when the customer screen is built:**

```python
CustomerPhoneFormSet = inlineformset_factory(
    Customer,
    CustomerPhone,
    fields=("number", "sort_order"),
    extra=1,
    min_num=1,
    validate_min=True,
)
```

**What this does not guarantee.** The admin's inline formset, the shell, imports
and `bulk_create` can all produce a phone-less customer. That is the price of
this option, and the reason item 9's service functions must be the only write
path.

**Not added:** a `UniqueConstraint` on `(customer, number)`. Duplicates remain
possible. It is one line and one schema change whenever duplicates become a real
complaint.

**Time.** 20 minutes when the customer form exists. Nothing today.

---

## 5. Duplicate customer names — not allowed

`customers/models.py:11` (`name_normalized`)

**Decided.** Two customers may not share a normalized name. The unique index
stays.

**What it means.** `José`, `Jose` and `JOSÉ` are one customer — which is the point
of normalizing at all. The cost: two genuinely different people called John Smith
cannot both be in the system.

**The bug to fix is the error message, not the rule.** A duplicate currently
raises `IntegrityError` — a 500, indistinguishable from a crash. Catch it in the
form:

```python
    def clean_name(self) -> str:
        name = self.cleaned_data["name"]
        normalized = Customer._normalize(name)
        if Customer.objects.filter(name_normalized=normalized).exists():
            raise ValidationError(
                "This customer already exists — open the record instead of "
                "creating a second one."
            )
        return name
```

Keep the database index as the backstop; the form message is for humans.

**Time.** 10 minutes, once the customer form exists.

---

## 6. Images: keep the upload, thumbnail as WebP

`orders/models.py:192-205` (`_build_thumbnail`)

**Decided.** The uploaded file is stored byte-for-byte. Only the thumbnail is
converted, to WebP.

**Why.** The original photo is evidence of what was agreed on a custom order;
re-encoding it throws away pixels for nothing. WebP thumbnails are roughly 30%
smaller than JPEG at equal quality, and WebP carries alpha — so the
`OSError: cannot write mode RGBA as JPEG` crash disappears instead of being
patched with `convert("RGB")`.

Pillow in this project is 13.0.0 and `features.check("webp")` returns `True`. AVIF
is available too and smaller again, but at 400px that is kilobytes for several
times the encode time.

**Fix the method:**

```python
    def _build_thumbnail(self) -> None:
        import io

        from django.core.files.base import ContentFile
        from PIL import Image

        with Image.open(self.img_file) as image:
            image.thumbnail((400, 400))
            buffer = io.BytesIO()
            image.save(buffer, format="WEBP", quality=80)
        stem = self.img_file.name.rsplit(".", 1)[0]
        name = f"{stem}_thumb.webp"
        self.thumbnail.save(name, ContentFile(buffer.getvalue()), save=False)
        type(self).objects.filter(pk=self.pk).update(thumbnail=self.thumbnail.name)
```

`thumbnail()` mutates in place, so the `with` block must wrap the save, not just
the open — otherwise the handle closes before the pixels are written.

**Two consequences.**

- The extension comes from the format you chose (`_thumb.webp`), never from
  `image.format`. A JPEG upload still produces a `.webp` thumbnail, and there is
  no branch on colour mode.
- HEIC photos from an iPhone cannot be opened by Pillow without `pillow-heif`.
  Only matters if photos arrive as files rather than through a browser picker.

**Time.** 10 minutes plus one test with an RGBA PNG.

---

## 7. `Order` has no `Meta.ordering`

`orders/models.py:64`

**Decided.** Newest first.

The other models declare `ordering`; `Order` does not, so `/pedidos/` gets rows in
whatever order Postgres returns them — which changes after a `VACUUM`.

```python
    class Meta:
        ordering = ("-created_at",)
```

**Time.** 1 minute.

---

## 8. `__str__` on three models

`products/models.py:158` (`KitOption`), `products/models.py:182`
(`FixedComponent`), `orders/models.py:176` (`OrderImage`)

**Decided.** All three. They currently print as `KitOption object (3)` in the
admin, the debugger and every error message. None of these depends on item 6.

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
with `list_display` and `search_fields`. It cannot enforce business rules — a
superuser edits any field — so it is never the primary surface.

**Migrations.** After items 1-8:

```bash
uv run manage.py makemigrations customers products orders
uv run manage.py migrate
```

**A trap worth knowing before you write model tests.** The three apps have an
empty `migrations/` package, which Django reads as "migrated app with zero
migrations" — so it creates no tables in the test database and every model test
fails with:

    django.db.utils.ProgrammingError: relation "orders_order" does not exist

Two ways out: generate the migrations (the normal fix, and item 9 anyway), or run
`pytest --no-migrations`, which builds the test schema straight from the models.
Without one of those a model test cannot pass, however correct the model is.

**Tests to add.** Eleven tests pass today and none of them touch these models,
which is why the branch's real defects survived. Five that pay for themselves:

1. `Order.total` is the items total with no discount.
2. A 10% discount on 2 × 100.00 gives 180.00.
3. A 50.00 amount discount on 2 × 100.00 gives 150.00.
4. A discount larger than the total clamps to 0.00, not a negative.
5. An order with no items totals 0.00.

Then one each: `Customer.save()` round-trip (does a saved customer have a `pk`
and a normalized name? — this single test catches a missing `super().save()`), a
kit that contains itself refused by `KitOption.clean()`, and
`Customer._normalize("  José  ") == "jose"`.

**Time.** 1 hour, most of it the admin.

---

## Order to work in

1. The three blockers — nothing above runs until `manage.py check` passes.
2. Items 1, 3, 7, 8 — all typing, no decisions left. About 45 minutes.
3. Item 6 — the thumbnail, plus the RGBA test. 10 minutes.
4. Item 9's migrations, then the tests. 1 hour.
5. Items 4 and 5 — both need the customer form, which does not exist yet. About
   30 minutes when it does.

Item 2 needs nothing.
