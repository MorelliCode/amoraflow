# Order totals: one rule, one writer

A design note for `orders/models.py`. It replaces the fix proposed in
`docs/models-review-part5.md`, findings 1, 2, 6 and 9: instead of four patches,
one rewrite.

Read part 5 first for the list of defects. This document only covers the shape
the code should take, and why the obvious fix is the wrong one.

**Time:** 2 hours, tests included.
**Files you touch:** `orders/models.py`, `orders/admin.py`,
`tests/test_orders_models.py`.
**Migrations:** none. The columns do not change, so there is nothing to migrate
and nothing to roll back in the database.

---

## 1. Why the obvious fix is wrong

Finding 2 in part 5 has a one-word fix: make the admin call
`update_payment_status()`. It works. It is also wrong, and the reason is worth
two minutes.

Ask where the rule lives. Today it lives in four places:

```
OrderItem.save()      -> order.update_payment_status()
OrderItem.delete()    -> order.update_payment_status()
OrderPayment.save()   -> order.recalculate_total() + order.update_payment_status()
OrderPayment.delete() -> order.update_payment_status()
OrderAdmin.save_related() -> order.recalculate_total()      <- the one-word fix
```

Two facts about that list decide everything.

**First, the one place that owns the numbers is missing from it.** `Order` is
where `total` and `payment_status` live, and `Order.save()` refreshes neither.
The class that owns a value does not maintain it; five other places do, each
remembering on the owner's behalf. That is why finding 2 exists at all — the
admin is not doing anything strange, it is simply the sixth volunteer.

**Second, the volunteers are optional.** Nothing breaks if a future form forgets
the call. The code still runs, the rows still write, and the two numbers quietly
go wrong. A rule that six places are asked to remember is not a rule. It is a
convention, and the next feature — a create screen, an import, a "duplicate
order" button — will not know about it.

The one-word fix makes the symptom disappear from the admin screen while leaving
that structure in place.

---

## 2. The idea: the order is the aggregate

An **aggregate** is an object whose parts cannot be changed from outside without
it noticing. Here, `Order` is the aggregate and `OrderItem`/`OrderPayment` are
its parts. A part does not own the order's arithmetic; the order does.

Stated as three rules, which is all this document asks you to remember:

**Rule 1 — one function computes both numbers, and writes nothing.**
Computation and storage are separate jobs. A function that both calculates and
saves cannot be tested without a database, cannot be called twice by accident
without a second write, and cannot be reasoned about by reading it. Split them.

**Rule 2 — one function writes them, with `QuerySet.update()` rather than
`save()`.**
This is the load-bearing detail. `update()` sends one SQL statement and never
calls a model method, so it cannot re-enter `Order.save()`. The recursion that
forced the current code to carry a `save=True` argument and to be called by hand
from the admin simply cannot happen.

**Rule 3 — every write path ends with `order.refresh_totals()`.**
The parent does it in its own `save()`, which covers the order's own fields
(discount, notes, delivery). The two children do it in their `save()` and
`delete()`, which covers items and payments. The admin does nothing, because
saving an order is saving an order.

Three rules, two methods, one place where the arithmetic is written down.

---

## 3. The code

Read the three blocks, then paste them in section 7. They are already verified —
see section 6 for the numbers.

### 3.1 Imports

At the top of `orders/models.py`, `Count` joins the import list:

```python
from django.db.models import (
    Count,
    DecimalField,
    ExpressionWrapper,
    F,
    Q,
    Sum,
)
```

### 3.2 The two methods on `Order`

These replace `items_total()`, `recalculate_total()` and
`update_payment_status()` — all three are deleted.

```python
    def totals(self) -> tuple[Decimal, str]:
        """The two derived numbers, read from the database, written nowhere."""
        line = ExpressionWrapper(
            F("unit_price") * F("quantity"),
            output_field=DecimalField(max_digits=10, decimal_places=2),
        )
        agg = self.items.aggregate(sum=Sum(line), count=Count("id"))
        total = agg["sum"] or Decimal("0.00")
        if self.discount_value is not None:
            if self.discount_type == self.DiscountType.PERCENT:
                total -= total * self.discount_value / 100
            elif self.discount_type == self.DiscountType.AMOUNT:
                total -= self.discount_value
        total = max(total, Decimal("0.00")).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

        paid = self.payments.aggregate(sum=Sum("amount"))["sum"] or Decimal("0.00")
        if total == 0 and paid == 0 and agg["count"]:
            status = self.PaymentStatus.PAID
        elif paid == 0:
            status = self.PaymentStatus.UNPAID
        elif paid < total:
            status = self.PaymentStatus.PARTIAL
        elif paid == total:
            status = self.PaymentStatus.PAID
        else:
            status = self.PaymentStatus.OVERPAID
        return total, status

    def refresh_totals(self) -> None:
        """Recompute both numbers and write them in a single UPDATE."""
        self.total, self.payment_status = self.totals()
        if self.pk:
            type(self).objects.filter(pk=self.pk).update(
                total=self.total, payment_status=self.payment_status
            )
```

Five details that are not decoration:

- **`Count("id")` rides in the same aggregate as the `Sum`.** One query returns
  both the item total and whether there are items at all, so the "a zero total
  with items means paid" rule stops costing a separate `exists()` round trip.
- **`agg["sum"] or Decimal("0.00")`** — `Sum` over zero rows is `None`, not `0`.
  Forgetting the `or` gives you `TypeError` on the first order with no items.
- **`paid == 0` in the first branch** is finding 1. Without it, an order that is
  free and then paid for says "Pago" and hides the money.
- **`max(total, Decimal("0.00"))`** — an amount discount larger than the total
  would go negative, and the `total >= 0` constraint would then reject the row.
- **`type(self).objects.filter(pk=self.pk).update(...)`** — one statement, both
  columns, no `save()`, therefore no re-entry and no recursion. `type(self)` so
  the method still works if the model is ever subclassed; this is the same trick
  `OrderImage._build_thumbnail` already uses at `models.py:278`.

### 3.3 `Order.save()`

New. There is no `Order.save()` today, so this is an addition, not a
replacement:

```python
    def save(self, *args: Any, **kwargs: Any) -> None:
        super().save(*args, **kwargs)
        if self.pk:                 # a new order has no items yet; nothing to total
            self.refresh_totals()
```

Why `if self.pk`: on the first save the row does not exist, so there is nothing
in `order_item` to sum, and `objects.filter(pk=None).update(...)` would be a
pointless query. On every later save the row exists and the numbers are
recomputed.

### 3.4 The children — same three lines, twice

`OrderItem` and `OrderPayment` keep their `save()` and `delete()` overrides, and
both bodies shrink to this. All the arithmetic leaves them.

```python
    def save(self, *args: Any, **kwargs: Any) -> None:
        super().save(*args, **kwargs)
        self.order.refresh_totals()

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        order = self.order
        result = super().delete(*args, **kwargs)
        order.refresh_totals()
        return result
```

Note what is *not* there any more: no `recalculate_total()`, no second
recalculation, no `update_payment_status()`. A child knows one thing — "after I
change, my order recomputes" — and knows nothing about discounts, rounding or
payment rules.

---

## 4. What you delete

Deleted from `orders/models.py`:

| Deleted | Where it went |
|---------|---------------|
| `items_total()` | the first two lines of `totals()` |
| `recalculate_total()` | the discount block inside `totals()` |
| `update_payment_status()` | the status block inside `totals()`, plus one line of `refresh_totals()` |
| the `save=True` parameter | nothing needs it; `update()` cannot recurse |
| `OrderPayment.save()`'s `recalculate_total()` line | `refresh_totals()` runs it once |

Deleted from `orders/admin.py`: the whole `save_related` override, lines 51 to
55. Keep `save_model` — it sets `created_by`, which has nothing to do with this.

Six definitions become two. The arithmetic appears once instead of four times,
and no class outside `Order` knows how it works.

---

## 5. Walk the admin, step by step

The one-word fix in part 5 existed because the admin saves the order and its
inlines in two stages. Follow the new code through that same flow:

1. Staff edits the discount on the order form and presses Save.
2. Django writes the order form first. That calls `Order.save()`.
3. `super().save()` writes the row — new discount included.
4. `refresh_totals()` reads the items (unchanged), applies the new discount,
   writes one `UPDATE`.
5. Django then saves the inline formsets. Items that did not change are not
   saved at all, so no further work happens. Items that did change call their
   own `save()`, which refreshes the order again.
6. The list screen shows the new total and the right status.

No step in that flow requires the admin to know anything. Step 4 is why a
discount-only edit now works, and it happens whether the edit came from the
admin, a shell, a test or a future form.

**Check it by hand once**, because reading is not running: open an unpaid order
in the admin, set the discount to 100%, save, and look at the order list. The
status must read "Pago" and the total 0,00. Before this change it reads
"Não pago" with a total of 0,00 — one derived value updated, the other not.

---

## 6. What was measured

The design was run against these models before this document was written, by
attaching the three methods to the classes in a throwaway test and driving the
real database. Ten behaviour checks passed: totals with and without a discount,
a discount larger than the total, all four statuses, both delete hooks, and the
discount-only edit from section 5. The query counts, taken with
`CaptureQueriesContext`:

| Operation | Before | After |
|-----------|--------|-------|
| Insert one payment | 8 queries | 4 queries |
| Insert one item | 4 queries | 4 queries |
| Save an order (discount change) | 1 query, and wrong | 4 queries, and right |

The payment insert falls from eight to four because the duplicate recalculation
is gone and the two `SUM(amount)` reads collapse into one. Three of the four
remaining queries are the insert itself, the items aggregate and the parent
update; the fourth is the payments sum.

An order save costs four because writing a row and recomputing a value are two
jobs: `UPDATE` the order, aggregate the items, aggregate the payments, `UPDATE`
the two derived columns. That is the price of rule 3, and it is stated again in
section 8.

---

## 7. How to apply it, in order

Work in this order. Each step ends with a command that tells you whether you are
still right.

**Step 1 — write the failing test first.** In `tests/test_orders_models.py`,
add:

```python
def test_discount_change_on_the_order_alone_resyncs() -> None:
    order = make_order()
    add_item(order, "100.00", 2)
    order.discount_type = Order.DiscountType.PERCENT
    order.discount_value = Decimal("100.00")
    order.save()

    order.refresh_from_db()
    assert order.total == Decimal("0.00")
    assert order.payment_status == Order.PaymentStatus.PAID
```

```bash
uv run pytest tests/test_orders_models.py -q
```

Expect one failure, `assert 'unpaid' == 'paid'`. If it passes, you are on the
wrong branch.

**Step 2 — add the two methods.** In `orders/models.py`, replace
`items_total()`, `recalculate_total()` and `update_payment_status()` with
`totals()` and `refresh_totals()` from section 3.2. Add `Count` to the imports.
Imports of `ExpressionWrapper`, `DecimalField`, `F`, `Sum` and `ROUND_HALF_UP`
stay — they are all still used.

**Step 3 — add `Order.save()`.** Paste section 3.3 directly under
`refresh_totals()`. `Any` is already imported at `models.py:2`.

```bash
uv run pytest tests/test_orders_models.py -q     # the step-1 test is green now
```

**Step 4 — shrink both children.** Replace the four overrides with section 3.4.
Do `OrderItem` and `OrderPayment` in the same commit, so no state exists where
one knows about discounts and the other does not.

**Step 5 — empty the admin.** Delete `OrderAdmin.save_related` (`admin.py:51-55`).
Leave `save_model` alone.

```bash
uv run pytest -q
uv run mypy .
uv run ruff check .
uv run manage.py check
```

All four must be clean. `mypy` is the useful one here: `totals()` has a typed
return, which is what `no-untyped-def` was complaining about in finding 4.

**Step 6 — the rest of the tests.** Add the other five from part 5, finding 8.
Two of them need a small change: the `add_discount` helper can lose its manual
`recalculate_total()` call, because `order.save()` now syncs:

```python
def add_discount(
    order: Order, discount_type: Order.DiscountType, value: str
) -> None:
    order.discount_type = discount_type
    order.discount_value = Decimal(value)
    order.save()
```

**Step 7 — update the status file.** Move findings 1, 2, 6 and 9 in
`docs/models-review-part5.md` to a "done, by the redesign" line, so the two
documents do not disagree.

**If something goes wrong.** There is no migration, so undoing is
`git checkout -- orders/models.py orders/admin.py tests/test_orders_models.py`.
Nothing in the database changed, which is the main reason this design is
preferable to a schema-level fix.

---

## 8. What this design does not fix

Three limits, stated so nobody is surprised later.

**Bulk and queryset writes still bypass everything.** `bulk_create()`,
`QuerySet.update()` and `QuerySet.delete()` never call a model method, no matter
how the method is written. Measured: a payment written with `bulk_create` leaves
the order stale at "Não pago". The design turns this from a silent hole into a
repairable one — calling `order.save()` afterwards fixes the numbers, because
the parent's save always recomputes. Nothing in the repo uses those paths today.
If one appears, put a comment above it.

**A child's hook uses the parent it holds in memory.** If another request changed
the discount between the parent being loaded and the item being saved,
`refresh_totals()` applies the stale discount. Today's code has the same hazard,
so this is not a regression, but it is a real one: two staff editing the same
order at the same moment. The one-query fix, on the day it matters, is
`self.order.refresh_from_db(fields=["discount_type", "discount_value"])`
at the top of the child hook.

**Saving an order now does hidden work.** Three queries the caller did not ask
for, and two columns the caller did not mention. It is the price of an aggregate
root: the object keeps itself consistent, at the cost of `save()` being more
than a row write. Saving many orders in a loop costs three queries each; in an
import script, use the bulk path and one `refresh_totals()` at the end. The
docstring on `save()` must say this, or the next reader will be surprised.

---

## 9. Alternatives, and why not

**Django signals (`post_save` on the children).** Same coverage as the overrides
and worse locality: behaviour that no reader will find, called implicitly by the
framework, and harder to test than the three lines it replaces. The current
overrides are the honest version of the same idea.

**A Postgres trigger that updates the parent on every child write.** The only
airtight option — it also covers `bulk_create`, raw SQL and any script. It costs
a hand-written `migrations.RunSQL`, it is invisible to anybody reading the
Python, and the in-memory object still disagrees with the row until refreshed.
Take it if a bulk import path with real money ever appears. Not for a shop with
three users.

**Drop `payment_status` to a property and annotate it in the queryset.** The
genuinely minimal option, and defensible if you never filter by it. It stops
being minimal the day an "unpaid orders" screen arrives, because the `Case/When`
annotation then has to mirror the Python rule — a second copy of exactly what
this design keeps in one place.

**Recompute `total` in SQL with a database view.** It moves the rules out of
Python, which means the admin, the tests and the ORM no longer share a
definition. Wrong direction.

---

## 10. Done when

- [ ] `orders/models.py` has `totals()`, `refresh_totals()` and `Order.save()`,
      and no longer has `items_total()`, `recalculate_total()` or
      `update_payment_status()`.
- [ ] `OrderItem` and `OrderPayment` each have the same four-line `save()` and
      four-line `delete()`.
- [ ] `admin.py` has no `save_related`.
- [ ] `grep -rn "recalculate_total\|update_payment_status\|items_total" orders/`
      prints nothing.
- [ ] `uv run pytest -q` passes, with one more test than this branch started
      with, and that test is
      `test_discount_change_on_the_order_alone_resyncs`.
- [ ] `uv run mypy .` and `uv run ruff check .` are clean.
- [ ] In the admin, an order taken from 200,00 to a 100% discount shows 0,00 and
      "Pago" without touching any item.
- [ ] An order with a 0,00 total and a 50,00 payment shows "Pago a mais".
- [ ] The `save()` docstring says what it recomputes, and why.
