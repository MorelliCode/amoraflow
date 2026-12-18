# Order totals: one rule, one writer

The design note behind `Order.total` and `Order.payment_status` in
`orders/models.py`.

**Status: applied** on `wip/add-models` (commits `2426c82` and `8e25067`). This
document describes the code as it stands, not a plan. Where this file and the
code disagree, the code wins — that was the decision recorded in
`docs/models-review-part6.md`, finding 15. The names in the code are
`calculate_total_and_payment_status()` and `update_totals()`.

**Read time:** 20 minutes.
**Files:** `orders/models.py`, `orders/admin.py`, `tests/test_orders_models.py`.
**Migrations:** none. The two columns did not change, so there is nothing to
migrate and nothing to roll back.

---

## 1. Why the obvious fix was wrong

Roughly what the code looked like before this rewrite:

```
OrderItem.save()         -> order.update_payment_status()
OrderItem.delete()       -> order.update_payment_status()
OrderPayment.save()      -> order.recalculate_total() + order.update_payment_status()
OrderPayment.delete()    -> order.update_payment_status()
OrderAdmin.save_related()-> order.recalculate_total()
```

Five places kept a rule that belongs to one class. Two facts about that list
decide everything.

**First, the one place that owns the numbers was missing from it.** `Order` is
where `total` and `payment_status` live, and `Order.save()` refreshed neither.
The owner of a value did not maintain it; five other places remembered on the
owner's behalf. The admin was not doing anything strange, it was simply the
sixth volunteer.

**Second, the volunteers were optional.** Nothing broke if a form forgot the
call. The code still ran, the rows still wrote, and the two numbers quietly went
wrong — for example when a discount changed and no item did. A rule that six
places are asked to remember is a convention, and the next feature will not know
about it.

The short fix (making the admin call the method) made the screen right and left
that structure in place.

---

## 2. The idea: the order is the aggregate

An **aggregate** is an object whose parts cannot be changed from outside without
the object noticing. Here `Order` is the aggregate; `OrderItem` and
`OrderPayment` are its parts. A part does not own the order's arithmetic.

Three rules, which is all you need to remember:

**Rule 1 — one function computes both numbers, and writes nothing.**
`calculate_total_and_payment_status()` only reads. It can be called twice with no
side effect, and it can be understood by reading it line by line.

**Rule 2 — one function writes them, with `QuerySet.update()` rather than
`save()`.**
This is the load-bearing detail. `update()` sends one SQL statement and never
calls a model method, so it cannot re-enter `Order.save()`. The recursion that
the old code had to dodge with a `save=True` flag cannot happen.

**Rule 3 — every write path ends with `order.update_totals()`.**
The order does it in its own `save()`, which covers the order's fields
(discount, notes, delivery). The two children do it in their `save()` and
`delete()`, which covers items and payments. The admin does nothing.

Three rules, two methods, one place where the arithmetic is written.

---

## 3. The code as it stands

Line numbers refer to `orders/models.py` at commit `8e25067`.

### 3.1 Imports (`:7`)

```python
from django.db.models import Count, DecimalField, ExpressionWrapper, F, Q, Sum
```

`Count` was added with the rewrite; the others were already used.

### 3.2 `calculate_total_and_payment_status()` (`:120-159`)

```python
    def calculate_total_and_payment_status(self) -> tuple[Decimal, str]:
        item_line_total = ExpressionWrapper(
            F("unit_price") * F("quantity"),
            output_field=DecimalField(max_digits=10, decimal_places=2),
        )
        aggregate = self.items.aggregate(sum=Sum(item_line_total), count=Count("id"))
        total = aggregate["sum"] or Decimal("0.00")

        if self.discount_value is not None:
            if self.discount_type == self.DiscountType.PERCENT:
                total -= total * self.discount_value / 100
            elif self.discount_type == self.DiscountType.AMOUNT:
                total -= self.discount_value
            else:
                raise ValueError(
                    "Unhandled discount state: "
                    + f"type={self.discount_type}, value={self.discount_value}"
                )

        total = max(total, Decimal("0.00")).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

        paid = self.payments.aggregate(sum=Sum("amount"))["sum"] or Decimal("0.00")
        item_count = aggregate["count"]
        paid_status = ""
        if (total == 0 and paid == 0 and item_count > 0) or (
            total > 0 and total == paid
        ):
            paid_status = self.PaymentStatus.PAID
        elif paid == 0:
            paid_status = self.PaymentStatus.UNPAID
        elif paid < total:
            paid_status = self.PaymentStatus.PARTIAL
        elif paid > total:
            paid_status = self.PaymentStatus.OVERPAID
        else:
            raise ValueError(f"Unhandled payment state: total={total}, paid={paid}")

        return total, paid_status
```

What each part is for:

- **One aggregate answers two questions.** `Sum` gives the money, `Count("id")`
  says whether there are any items at all. That second answer is what the "free
  order counts as paid" rule needs, and it costs no extra query.
- **`aggregate["sum"] or Decimal("0.00")`** — `Sum` over zero rows is `None`, not
  zero. Without the `or`, the first order with no items raises `TypeError`.
- **The discount block.** Percent and amount, then `max(..., 0)` so an amount
  discount larger than the total clamps to zero instead of going negative (a
  negative total would also be refused by the `total >= 0` constraint).
- **`ROUND_HALF_UP`.** `quantize()` defaults to banker's rounding, which turns
  10.005 into 10.00. Money rounds half up.
- **The `else: raise ValueError` after the discount.** With the two
  `DiscountType` choices, this branch cannot be reached today; it is kept as a
  precaution, so an unrecognised value fails loudly instead of being silently
  ignored. The same applies to the `else: raise ValueError` at the bottom of the
  status chain. If you add a third discount type or a fifth payment status, these
  are the lines that will tell you when you forget a branch.
- **`paid_status = ""` before the chain.** Without it, a type checker cannot
  prove the chain covers every case and complains that `paid_status` may be
  unbound. The value is overwritten on every path that returns.
- **The first status branch is two conditions in one.** `(total == 0 and paid ==
  0 and item_count > 0)` is "a comp": nothing owed, nothing paid, at least one
  item. `(total > 0 and total == paid)` is "paid in full". They are joined
  because both end in `PAID`. The `total > 0` in the second half is what keeps
  the bug from part 5 finding 1 out: without it, a 0,00 order that took 50,00
  would be called "Pago" instead of "Pago a mais".

### 3.3 `update_totals()` (`:161-166`)

```python
    def update_totals(self) -> None:
        self.total, self.payment_status = self.calculate_total_and_payment_status()
        if self.pk:
            type(self).objects.filter(pk=self.pk).update(
                total=self.total, payment_status=self.payment_status
            )
```

- **One statement, two columns** — no `save()`, therefore no re-entry into
  `Order.save()` and no recursion.
- **`type(self)`** so the method keeps working if the model is ever subclassed.
  The same trick is used in `OrderImage._build_thumbnail` (`:326`).
- **`if self.pk`** — an object that has not been saved yet has nothing to update.

### 3.4 `Order.save()` (`:168-177`)

```python
    def save(self, *args: Any, **kwargs: Any) -> None:
        """
        Save the row, then recompute total and payment_status from the items and payments.

        Runs on insert as well as on update, and costs three queries beyond the row write: two
        aggregates and one UPDATE of the two columns. For a bulk import, use the bulk paths and
        call update_totals() once per order afterwards.
        """
        super().save(*args, **kwargs)
        self.update_totals()
```

Two things to know.

**It runs on insert too.** A brand-new order has no items, so the recompute
computes 0,00 and "Não Pago" — correct, and it costs three queries the first
save does not need. That is a deliberate simplification: one code path, no
"is this an insert?" branch to get wrong. The docstring says so.

**The docstring is the contract.** "Saving an order costs three extra queries"
is not obvious from `obj.save()`, so it is written down where the caller looks.
If you ever remove those sentences, the next reader will be surprised.

> **Known blemish.** In the file as committed, the docstrings of
> `Order.save()` (`:170-174`), `OrderItem.save()` (`:225-229`) and
> `OrderPayment.save()` (`:277-281`) carry trailing spaces and a `│` character at
> the end of every line, from a paste through a terminal border. It is cosmetic
> and `ruff format` does not remove it. Retype those three docstrings or strip
> the junk; do not copy them from this document's snippets without checking.

### 3.5 The children (`OrderItem` `:223-238`, `OrderPayment` `:275-290`)

Both classes carry the same two methods. All the arithmetic has left them.

```python
    def save(self, *args: Any, **kwargs: Any) -> None:
        """
        Save the row, then recompute total and payment_status from the items and payments.
        ...
        """
        super().save(*args, **kwargs)
        self.order.update_totals()

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        order = self.order
        result = super().delete(*args, **kwargs)
        order.update_totals()
        return result
```

Each class also has a class docstring saying, in two sentences, that
`Order.total` and `Order.payment_status` are kept in step by these hooks, and
that bulk writes bypass model methods and must call `order.update_totals()` once
at the end. That note is the only defence against a future import script.

A child knows one thing — "after I change, my order recomputes" — and nothing
about discounts, rounding or payment rules.

### 3.6 The admin (`orders/admin.py`)

- `list_filter` (`:37`) now includes `payment_status`, so the column added for
  filtering is actually filterable.
- There is no `save_related` override any more; only `save_model` (`:44-49`)
  remains, and it sets `created_by`, which has nothing to do with totals.

---

## 4. What was deleted

| Deleted | Where it went |
|---------|---------------|
| `items_total()` | the first two lines of `calculate_total_and_payment_status()` |
| `recalculate_total()` | the discount block inside the same method |
| `update_payment_status()` | the status block, plus one line of `update_totals()` |
| `paid_amount` property | the `paid` local in `calculate_total_and_payment_status()` |
| the `save=True` parameter | nothing needs it; `update()` cannot recurse |
| `OrderPayment.save()`'s extra `recalculate_total()` line | `update_totals()` runs it once |
| `OrderAdmin.save_related()` | `Order.save()` does it |

Six definitions became two. The arithmetic appears once, and no class outside
`Order` knows how it works.

---

## 5. Walk the admin, step by step

The admin saves an order and its inlines in two stages. Follow the code through
that flow:

1. Staff edits the discount on the order form and presses Save.
2. Django writes the order form first. That calls `Order.save()`.
3. `super().save()` writes the row, new discount included.
4. `update_totals()` reads the items (unchanged), applies the new discount,
   writes one `UPDATE`.
5. Django then saves the inline formsets. Unchanged items are not saved at all;
   changed items call their own `save()`, which refreshes the order again.
6. The list screen shows the new total and the new status.

No step requires the admin to know anything. Step 4 is why a discount-only edit
works, whichever surface made it — admin, shell, test or a future form.

**Check it by hand once.** Open an unpaid order in the admin, set the discount
to 100%, save, look at the list. Status must read "Pago" and total 0,00.

---

## 6. What was measured

Measured against Postgres on `127.0.0.1:5432` with a throwaway test that ran the
real code (the test was removed afterwards). The query counts come from
`CaptureQueriesContext`:

| Operation | Before the rewrite | Now |
|-----------|--------------------|-----|
| Insert one payment | 8 queries | 4 queries |
| Insert one item | 4 queries | 4 queries |
| Save an existing order (discount change) | 1 query, and the status stayed wrong | 4 queries, and both numbers are right |
| Create a new order | 1 query | 4 queries |

The payment insert fell from eight to four because the duplicate recalculation
is gone and the two `SUM(amount)` reads became one. Of the four: the `INSERT`,
the items aggregate (`SUM` + `COUNT` in one), the payments aggregate, and one
`UPDATE` of both columns.

A new order costs four because `Order.save()` recomputes on insert too (section
3.4). If that ever matters, it is one `if` — but it is not currently a cost worth
a branch.

Behaviour, also measured on the same run:

- a 0,00 total with a 50,00 payment is `overpaid`
- deleting the only payment returns the order to `unpaid`
- deleting the only item sets the total to 0,00 and the status to `unpaid`
- `bulk_create` of a payment leaves the order `unpaid`; calling `order.save()`
  afterwards repairs it to `paid`

Test count: `tests/test_orders_models.py` holds 16 tests, all green. The whole
suite on that run: 34 passed, 1 failed
(`tests/test_products_models.py::test_kit_cannot_contain_itself`), which is a
products test and unrelated to this file.

---

## 7. How to check it, and how to change it safely

### 7.1 Commands

```bash
cd ~/repos/amoraflow

# the tests for these models
uv run pytest tests/test_orders_models.py -q

# the whole suite
uv run pytest -q

# type gate and linter
uv run mypy .
uv run ruff check .
uv run ruff format --check .

# model and migrations agree
uv run manage.py makemigrations --check --dry-run
```

The database must be up for pytest (`docker compose up -d db`, then wait for
`pg_isready -h 127.0.0.1 -p 5432` to say "accepting connections"). Without it
every database test errors at setup with `connection refused`, which looks like
a code failure and is not one.

### 7.2 What the 16 tests lock in

| Tests | What they prove |
|-------|-----------------|
| `test_total_order_no_items_equals_zero`, `test_total_items_total_without_discount`, `test_items_total_with_ten_percent_discount`, `test_items_total_with_ten_bucks_discount`, `test_discount_bigger_than_total_equals_zero` | the total arithmetic, including the clamp |
| `test_order_with_no_items_has_unpaid_payment_status`, `..._items_no_price_has_paid...`, `..._without_payment_has_unpaid...`, `..._partial_payment_has_partial...`, `..._full_payment_has_paid...` | the four statuses on the happy paths |
| `test_discount_change_on_the_order_resyncs` | rule 3 from the parent's own `save()` |
| `test_zero_total_order_that_takes_order_is_overpaid` | part 5 finding 1 (free order that took money) |
| `test_overpaid_order_has_payment_status_overpaid` | the `overpaid` branch |
| `test_deleting_only_payment_returns_payment_status_unpaid`, `test_deleting_only_item_sets_total_to_zero` | both `delete()` hooks |
| `test_saving_with_update_fields_resyncs_order` | `item.save(update_fields=[...])` still refreshes the order |

Each test reads the value from the instance and then after
`refresh_from_db()`. That second read is the one that matters: saving an item
updates the row through **another** Python object, so without a refresh you are
asserting on a value that was never written.

### 7.3 If you add a discount type

1. Add the choice to `Order.DiscountType` (`:24-26`).
2. Add an `elif` in `calculate_total_and_payment_status()` (`:128-137`). If you
   forget, the `else: raise ValueError` fires the moment a row uses it — that is
   what the branch is for.
3. Add one test that applies it and asserts the total.

### 7.4 If you add a payment status

1. Add the choice to `Order.PaymentStatus` (`:28-32`).
2. Add the condition to the chain in `calculate_total_and_payment_status()`
   (`:146-157`), in the right order: the branches are checked top to bottom, and
   the first match wins. Put specific cases above general ones.
3. Add a test for a combination that reaches the new branch.

### 7.5 The rules that must not be broken

- **Never add another writer.** Do not call `update_totals()` from the admin, a
  form, a signal or a view. `Order.save()` and the four child hooks are the only
  callers; a fifth one is how the old bug came back.
- **Never use `save()` inside `update_totals()`.** `update()` is what makes
  re-entry impossible. Changing it to `save(update_fields=...)` brings back the
  infinite recursion the old `save=True` flag existed to hide.
- **Bulk writes.** After `bulk_create`, `QuerySet.update()` or `QuerySet.delete()`
  on items or payments, call `order.update_totals()` once, inside
  `transaction.atomic()` if more than one order is involved. The class docstrings
  on `OrderItem` and `OrderPayment` say this; they are the reminder.

---

## 8. What this design does not fix

**Bulk and queryset writes still bypass everything.** `bulk_create()`,
`QuerySet.update()` and `QuerySet.delete()` never call a model method. Measured:
a payment written with `bulk_create` leaves the order stale at "Não Pago". The
design makes that repairable — `order.save()` recomputes and fixes it — but it
does not prevent it. Any such code needs the manual call described in 7.5.

**A child's hook uses the parent it holds in memory.** If another request changed
the discount between the parent being loaded and the item being saved,
`update_totals()` applies the stale discount. That hazard predates the rewrite
and is only real with two people editing one order at once. The one-query fix,
on the day it matters: `self.order.refresh_from_db(fields=["discount_type",
"discount_value"])` at the top of the child hook.

**Saving an order now does hidden work.** Three queries the caller did not ask
for. That is the price of the aggregate owning its numbers, and the docstrings
say so. In an import script that saves many orders, use the bulk path and one
`update_totals()` per order at the end instead of `save()` in a loop.

---

## 9. Alternatives, and why not

**Django signals (`post_save` on the children).** Same coverage as the overrides
and worse locality: behaviour that no reader finds, called implicitly by the
framework, harder to test than the three lines it replaces.

**A Postgres trigger.** The only airtight option — it also covers `bulk_create`,
raw SQL and scripts. It costs a hand-written `migrations.RunSQL`, is invisible to
anyone reading the Python, and the in-memory object still disagrees with the row
until refreshed. Worth it only if a bulk import with real money appears.

**Drop `payment_status` to a property and annotate it in the queryset.** Minimal,
and defensible if you never filter by it. It stops being minimal the day an
"unpaid orders" screen arrives, because the `Case/When` annotation must mirror
the Python rule — a second copy of what this design keeps in one place. The
admin's `list_filter` already uses the column now, so that day has arrived.

**Recompute `total` in SQL with a database view.** Moves the rules out of
Python, so the admin, tests and ORM stop sharing one definition.

---

## 10. Status

Applied and verified:

- [x] `orders/models.py` has `calculate_total_and_payment_status()`,
      `update_totals()`, `Order.save()`, and no `items_total()`,
      `recalculate_total()`, `update_payment_status()` or `paid_amount`.
- [x] `OrderItem` and `OrderPayment` each carry the same `save()` and `delete()`
      hooks, plus the class docstring naming the bulk-write rule.
- [x] `orders/admin.py` has no `save_related`; `list_filter` includes
      `payment_status`.
- [x] `uv run pytest tests/test_orders_models.py -q` → 16 passed.
- [x] A 0,00 total with a 50,00 payment reads "Pago a mais".
- [x] A 100% discount on an unpaid order makes it "Pago" without touching an item
      (`test_discount_change_on_the_order_resyncs`).
- [x] `uv run manage.py makemigrations --check --dry-run` → no changes
      (`orders/migrations/0003_order_order_delivery_needs_address.py` exists).
- [x] The `save()` docstrings say what the method recomputes and what it costs.

Open, outside this design note (from the same run):

- [ ] Three docstrings carry stray `│` characters and trailing spaces (section
      3.4).
- [ ] `uv run mypy .` reports 12 errors in `tests/test_customers_models.py` and
      `tests/test_products_models.py` — not in `orders/`.
- [ ] `uv run ruff check .` reports 2 errors in `tests/test_products_models.py`.
- [ ] `uv run pytest -q` has one failing test,
      `tests/test_products_models.py::test_kit_cannot_contain_itself`.
- [ ] The manual admin check in section 5 has not been clicked through by hand.
