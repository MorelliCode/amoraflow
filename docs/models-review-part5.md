# Orders models — Part 5: the payment status cache

A review of `orders/models.py` and `tests/test_orders_models.py` on
`wip/add-models`, written so that someone who has never opened these files can
do the work. Part 4 (`docs/models-review-part4.md`) decided what the models
should say. This part is about the code that keeps `total` and `payment_status`
correct after every write.

**Time:** 3 to 4 hours, in the order given at the end.
**Files you touch:** `orders/models.py`, `orders/admin.py`,
`tests/test_orders_models.py`, one new migration.

**What the branch does today.** The last four commits (`a6fb675` … `8614a1e`)
turned `Order.payment_status` from a read-only property into a stored database
column, and made `OrderItem` and `OrderPayment` save/delete update the parent
order. All ten tests in `tests/test_orders_models.py` pass. Every bug below sits
outside what those ten tests look at.

---

## Status

| # | Item | Group | Work left |
|---|------|-------|-----------|
| 1 | Money received on a 0.00 order is hidden | Must fix | 2 lines |
| 2 | Discount edit leaves the status stale | Must fix | 1 word in `admin.py` |
| 3 | The new column is not backfilled | Must fix if the DB has orders | 1 migration |
| 4 | The type check now fails | Must fix | 3 signatures |
| 5 | Bulk and queryset writes skip the update | Should fix | decision + comment |
| 6 | The same sums run twice per payment | Should fix | 2 lines |
| 7 | Two rules live where nothing runs them | Should fix | 1 constraint |
| 8 | The risky new code has no test | Should fix | 6 tests |
| 9 | An argument nobody passes | Nice to have | 3 lines |
| 10 | Test helpers that drop arguments | Nice to have | 5 lines |
| 11 | Every image save re-encodes the file | Nice to have | 3 lines |
| 12 | A typo in a message | Nice to have | 1 word |

Check the state of the repo before you start:

```bash
cd ~/repos/amoraflow
git switch wip/add-models
uv run pytest -q          # expect: 10 passed
uv run mypy .             # expect: 5 errors, all in orders/models.py (finding 4)
```

---

## Read this first: three ideas

You need these three ideas to follow the rest of the document. None takes more
than a minute.

**1. A derived value is a number you can compute from other numbers.** The
order total is derived: it is the sum of the items, minus the discount. The
payment status is derived too: compare the payments with the total. Nothing new
is learned by storing a derived value, so storing one is always a decision to
keep a copy up to date.

**2. A side effect is code that changes something other than itself.** Here,
saving one item changes its parent order. That is a side effect. Side effects
are how the copy stays current — and every bug in this document comes from a
path that writes the row without going through the side effect.

**3. The database is not the model.** Django lets you write rows without calling
`Model.save()`. `bulk_create`, `QuerySet.update()` and `QuerySet.delete()` all
send SQL directly. If your logic lives in `save()`, those three paths never run
it.

---

## Must fix

### 1. Money received on a 0.00 order is hidden

`orders/models.py:147-156`

**What the code does.** `update_payment_status()` walks down a chain of `if`
branches and stops at the first one that matches. The first branch says: if the
total is 0 and the order has items, the order is `paid`.

**The problem.** That branch runs before the code ever looks at how much money
arrived, so any amount on a 0.00 order is invisible. A 100% discount that the
customer pays for anyway, or a comp plus a tip, both report `paid`. The
`overpaid` value — which exists for exactly this case — can never be reached on
a 0.00 total.

**See it yourself.** Add this test to `tests/test_orders_models.py` and run
`uv run pytest tests/test_orders_models.py -q -k zero_total_money`. It fails
today:

```python
def test_zero_total_order_that_still_takes_money_is_overpaid() -> None:
    order = make_order()
    add_item(order, "0.00", 1)                      # free item, total 0.00
    add_payment(order, OrderPayment.Method.CASH, "50.00")

    order.refresh_from_db()
    assert order.payment_status == Order.PaymentStatus.OVERPAID
```

**The fix.** Read the money once, into a local variable, then use it in the
branch. Two changes: add `paid == 0` to the first branch, and replace every
`self.paid_amount` with `paid`. The full method after the fix:

```python
    def update_payment_status(self) -> None:
        """Set total and payment_status from the items and the money received."""
        # total 0 (a 100% discount or a comp) means nothing is owed: Paid.
        self.recalculate_total()
        paid = self.paid_amount
        if self.total == 0 and paid == 0 and self.items.exists():
            new_status = self.PaymentStatus.PAID
        elif paid == 0:
            new_status = self.PaymentStatus.UNPAID
        elif paid < self.total:
            new_status = self.PaymentStatus.PARTIAL
        elif paid == self.total:
            new_status = self.PaymentStatus.PAID
        else:
            new_status = self.PaymentStatus.OVERPAID

        if new_status != self.payment_status:
            self.payment_status = new_status
            self.save(update_fields=["payment_status"])
```

Note the signature: the `save=True` argument is gone. That is finding 9 — do it
in the same edit, because the `if save:` line has to be rewritten anyway.

Why the local matters: `self.paid_amount` is a property, and a property runs its
body every time it is read. Reading it three times means three `SELECT
SUM(amount)` queries. See finding 6.

**If we skip it.** The shop takes 50.00, the screen says "Pago", and the money
exists only in the drawer.

**Time.** 10 minutes.

---

### 2. Editing only a discount leaves the status stale

> **Superseded.** Do not apply the one-line fix below. `docs/order-totals-refresh.md`
> replaces it: the order refreshes itself in `save()`, and the admin needs no
> change at all. This section stays for the diagnosis and the test.

`orders/models.py:158-161` (the save inside `update_payment_status`) and
`orders/admin.py:51-55`

**What the code does.** `OrderAdmin.save_related()` runs after the admin has
saved the order and all its inline formsets. It calls
`form.instance.recalculate_total()` and nothing else.

**The problem.** `recalculate_total()` writes `total`. It does not touch
`payment_status`, and `Order.save()` does not either. So a change that only
touches the order — a new discount, a corrected amount — updates one derived
value and not the other. They now disagree, and the model's own comment at
`models.py:145` is false.

This is not theoretical. With the current code, an unpaid order of 100.00 given
a 100% discount in the admin ends up with `total = 0.00` and
`payment_status = unpaid`. The rule says it should be `paid`.

**See it yourself.** The test has to go through the admin, because the admin is
where the missing call lives. Calling `update_payment_status()` directly in a
test passes today and proves nothing — the method was never the problem.

Put the three imports at the top of `tests/test_orders_models.py` with the
existing ones, then the helper and the test at the end of the file.

```python
from django.contrib import admin
from django.http import HttpRequest

from orders.admin import OrderAdmin


class FakeForm:
    """Stands in for the admin's ModelForm, which only has to expose .instance."""

    def __init__(self, instance: Order) -> None:
        self.instance = instance

    def save_m2m(self) -> None:
        pass


def test_admin_save_related_resyncs_payment_status() -> None:
    order = make_order()
    add_item(order, "100.00", 2)                    # total 200.00
    order.discount_type = Order.DiscountType.PERCENT
    order.discount_value = Decimal("100.00")
    order.save()

    # exactly what the admin runs after saving the order and its inlines
    OrderAdmin(Order, admin.site).save_related(
        HttpRequest(), FakeForm(order), [], False
    )

    order.refresh_from_db()
    assert order.total == Decimal("0.00")
    assert order.payment_status == Order.PaymentStatus.PAID
```

It fails today with `assert 'unpaid' == 'paid'`, and the `total` assert passes
— which is the whole bug in one line: one derived value updated, the other not.

**The fix.** One word in the admin. Line 55 of `orders/admin.py`:

```python
    def save_related(
        self, request: HttpRequest, form: Any, formsets: Any, change: bool
    ) -> None:
        super().save_related(request, form, formsets, change)
        form.instance.update_payment_status()
```

`update_payment_status()` recalculates the total as its first line, so it
replaces `recalculate_total()` rather than joining it. Calling both would do
the sums twice.

Why not override `Order.save()` to do this automatically? Because
`update_payment_status()` ends with `self.save(update_fields=["payment_status"])`,
and `recalculate_total()` ends with `self.save(update_fields=["total"])`. Put
the call in `save()` and saving an order calls `save()`, which calls `save()`,
which calls… Django does not stop you. That is an infinite loop, not a bug you
debug twice.

**If we skip it.** Staff learn to distrust the status column. It is correct only
by accident, when someone next edits an item or a payment.

**Time.** 10 minutes, the test included.

---

### 3. The new column arrives with no backfill

`orders/migrations/0002_order_payment_status.py:16`

**What the code does.** The migration adds the column with
`default='unpaid'`.

**The problem.** A default fills every existing row. Every order that existed
before this deploy is now "Não Pago" — including the fully paid ones. The status
only becomes true again if an item or a payment is saved afterwards, which is
not going to happen for last month's orders.

**First, find out whether this matters.** A brand-new development database has
no orders, and then this finding can be skipped. Ask:

```bash
uv run manage.py shell -c "from orders.models import Order; print(Order.objects.count())"
```

0 means skip this item. Anything else means the backfill is required.

**The fix.** A data migration. `models.py` is the past, us the present: a
migration must use the models *as they were at that point in time*, which is
why it takes `apps` and asks for the historical model instead of importing
`Order`.

Create the file:

```bash
uv run manage.py makemigrations orders --empty --name backfill_payment_status
```

Then fill it in. Only the middle function is yours; the rest is the shape
Django expects:

```python
from decimal import Decimal

from django.db import migrations
from django.db.models import Sum


def forwards(apps, schema_editor):
    Order = apps.get_model("orders", "Order")
    OrderItem = apps.get_model("orders", "OrderItem")
    OrderPayment = apps.get_model("orders", "OrderPayment")

    for order in Order.objects.all():
        paid = (
            OrderPayment.objects.filter(order=order).aggregate(t=Sum("amount"))["t"]
            or Decimal("0.00")
        )
        has_items = OrderItem.objects.filter(order=order).exists()

        if order.total == 0 and paid == 0 and has_items:
            status = "paid"
        elif paid == 0:
            status = "unpaid"
        elif paid < order.total:
            status = "partial"
        elif paid == order.total:
            status = "paid"
        else:
            status = "overpaid"

        Order.objects.filter(pk=order.pk).update(payment_status=status)


class Migration(migrations.Migration):

    dependencies = [("orders", "0002_order_payment_status")]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
```

Two details that are not decoration:

- `migrations.RunPython.noop` as the second argument is the reverse operation.
  Without it, `migrate orders 0002` refuses to run. Do not write a reverse that
  guesses an old status.
- `filter(...).update(...)` instead of `order.save()` — during a migration you
  want one column written and nothing else touched.

The loop is one query per order. At a few hundred orders that is fine. At ten
thousand, rewrite it as a single `update()` with a `Subquery`; not today.

**Time.** 20 minutes.

---

### 4. The type check now fails

`orders/models.py:144, 197, 201, 233, 238`

**What the code does.** The project runs `mypy` with `strict = true`
(`pyproject.toml:39-41`). In strict mode every function parameter needs a type.

**The problem.** `uv run mypy .` reports exactly five errors, all on lines added
by this branch. The rest of the repo was clean, so the branch broke a gate that
was green. Measured today:

```
orders/models.py:144: error: Function is missing a type annotation for one or more parameters  [no-untyped-def]
orders/models.py:197: error: Function is missing a type annotation for one or more parameters  [no-untyped-def]
orders/models.py:201: error: Function is missing a type annotation  [no-untyped-def]
orders/models.py:233: error: Function is missing a type annotation for one or more parameters  [no-untyped-def]
orders/models.py:238: error: Function is missing a type annotation  [no-untyped-def]
```

**The fix.** Three signatures, used four times. Line 144 disappears on its own
once you drop the `save` argument from finding 9. `Any` is already imported at
the top of the file (`models.py:2`), and `tuple[int, dict[str, int]]` is the
return type Django's own stubs declare for `delete()`.

```python
    def save(self, *args: Any, **kwargs: Any) -> None:
        super().save(*args, **kwargs)
        self.order.update_payment_status()

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        order = self.order
        result = super().delete(*args, **kwargs)
        order.update_payment_status()
        return result
```

Both go on `OrderItem` and on `OrderPayment`. `OrderPayment` also loses its
`recalculate_total()` line (finding 6), so copy the version below into both
classes rather than editing each one differently:

```python
    # inside OrderPayment
    def save(self, *args: Any, **kwargs: Any) -> None:
        super().save(*args, **kwargs)
        self.order.update_payment_status()
```

Why `*args` and `**kwargs` at all, instead of naming the arguments? Named
arguments differ between versions of Django and between `save()` and `delete()`
(`save(update_fields=…)` versus `delete(using=…)`). Passing them straight
through keeps the override working whatever the caller passes — and
`OrderImage.save()` at line 260 already does exactly this.

**If we skip it.** The check that protects every future merge is red, and after
a week everyone learns to push past it.

**Time.** 10 minutes.

---

## Should fix

### 5. Bulk and queryset writes skip the update

`orders/models.py:197-206` and `233-243`

**What the code does.** The syncing lives inside `save()` and `delete()` on the
two child models. That covers `OrderItem.objects.create(...)` and
`instance.delete(...)`, which is what the admin and the tests use.

**The problem.** Django has methods that skip both. `bulk_create()`,
`QuerySet.update()` and `QuerySet.delete()` write rows with plain SQL and never
call a model method. Measured today, on this code:

| Call | Total on the order | Status on the order |
|------|--------------------|---------------------|
| `OrderPayment.objects.create(... 100.00)` | 100.00 ✓ | paid ✓ |
| `OrderPayment.objects.bulk_create([...])` | 100.00 ✗ stale | unpaid ✗ wrong |
| `OrderItem.objects.filter(order=o).delete()` | 100.00 ✗ stale | unpaid ✗ wrong |

Nothing in the repo uses those three calls today, so this is not a bug yet. It
is a trap: the first import script, correction script or cleanup will hit it,
and the symptom is a total that disagrees with its own items.

**The fix.** Decide who owns the numbers, then write it down. The smallest
version that works today:

1. Keep the `save()` / `delete()` overrides (they are what makes the admin work).
2. Write the rule in the model docstring, where the next person will read it:

```python
class OrderItem(models.Model):
    """One line of an order.

    `Order.total` and `Order.payment_status` are kept in step by save() and
    delete() on this class, and on OrderPayment. Django's bulk_create(),
    QuerySet.update() and QuerySet.delete() bypass model methods, so any code
    that writes many rows at once must call `order.update_payment_status()`
    once at the end.
    """
```

3. If a bulk path is ever written, wrap the bulk write and that one call in
`transaction.atomic()` so a failure cannot leave the parent half-updated.

If instead you decide the numbers should not be stored at all, read the section
"The architecture question, in plain words" at the end. That option deletes
about 50 lines and this finding with them.

**Time.** 5 minutes for the comment, 30 if you go the other way.

---

### 6. The same sums run twice per payment save

`orders/models.py:235-236` and `149-153`

**What the code does.** `OrderPayment.save()` calls `recalculate_total()`, then
`update_payment_status()`, whose first line calls `recalculate_total()` again.

**The problem.** The work happens twice: the items sum runs twice, and the
`total` column is written twice with the same value. On top of that,
`self.paid_amount` is read in three branches — and because it is a property,
each read is another `SELECT SUM(amount)`. Measured on this code, one payment
insert runs eight queries:

```
1  INSERT INTO orders_orderpayment ...
2  SELECT SUM(unit_price * quantity) ...      <- recalculate_total (call 1)
3  UPDATE orders_order SET total = 10.00 ...
4  SELECT SUM(unit_price * quantity) ...      <- recalculate_total (call 2)
5  UPDATE orders_order SET total = 10.00 ...  <- same value, again
6  SELECT SUM(amount) ...                     <- paid_amount, read 1
7  SELECT SUM(amount) ...                     <- paid_amount, read 2
8  UPDATE orders_order SET payment_status = 'partial' ...
```

**The fix.** Two lines. Delete the `recalculate_total()` call from
`OrderPayment.save()` — `update_payment_status()` already starts with it. And
use the `paid` local from finding 1, which removes the repeated sums.

After both, a payment insert runs five queries, and each number is computed
once. Same result, less work, and one obvious owner.

```python
    # inside OrderPayment
    def save(self, *args: Any, **kwargs: Any) -> None:
        super().save(*args, **kwargs)
        self.order.update_payment_status()
```

**Why it is listed as should-fix, not must-fix.** Nothing is wrong on screen;
this is wasted work. It is worth doing now because the duplicate hides which
function owns the numbers, and that confusion already produced findings 1, 2
and 5.

**Time.** 5 minutes.

---

### 7. Two business rules live where nothing runs them

`orders/models.py:98-110`

**What the code does.** `clean()` refuses a delivery order with no address, and
refuses an active order with no delivery date.

**The problem.** Django calls `clean()` from `full_clean()`, and `full_clean()`
is not called by `save()`. Forms call it; direct writes do not. Measured today,
both of these succeed and store invalid rows:

```python
Order.objects.create(customer_name="Ana", customer_phone="+55",
                     status=Order.Status.IN_PRODUCTION)          # no delivery date
Order.objects.create(customer_name="Ana", customer_phone="+55",
                     delivery_type=Order.DeliveryType.DELIVERY,
                     delivery_address="")                        # no address
```

Compare with `OrderItem.quantity >= 1` and `Order.total >= 0`: those are
`CheckConstraint`s, so Postgres refuses the row whatever path wrote it. The
rules in `clean()` are the only ones with no backstop.

**The fix, part one — the address rule becomes a constraint.** This one is
expressible in SQL and does not conflict with anything:

```python
            models.CheckConstraint(
                condition=~Q(delivery_type="delivery") | ~Q(delivery_address=""),
                name="order_delivery_needs_address",
            ),
```

Add it inside `Order.Meta.constraints`, then:

```bash
uv run manage.py makemigrations orders
uv run manage.py migrate
uv run pytest -q
```

Keep `clean()` as well. A constraint violation raises `IntegrityError`, which
the user sees as a 500; `clean()` is what produces a sentence a human can act
on. This is the same "index as backstop, form message for humans" pattern that
part 4 chose for duplicate customer names. The rule is written twice on purpose.

**The fix, part two — the delivery-date rule stays where it is.** Do not turn
this one into a constraint. `Order.status` defaults to `scheduled`, and
`scheduled` is one of the three active statuses, so a brand-new order is active
before it has a date. A constraint would refuse to create any order at all —
every test in `tests/test_orders_models.py` creates one. The rule is a *form*
rule: it belongs in `clean()`, and part 4 already decided that
(`docs/models-review-part4.md`, item 2).

One consequence to know: `~Q(delivery_type="delivery")` renders as
`NOT (delivery_type = 'delivery')`. That is only correct because both columns
are `NOT NULL` — a `NULL` would make the whole comparison unknown and the
constraint would pass. If either column ever becomes nullable, rewrite the
constraint.

**Time.** 20 minutes.

---

### 8. The risky new code has no test

`tests/test_orders_models.py`

**What the code does.** The ten tests cover totals and the four status values
for the happy path: no items, free items, no payment, partial, full.

**The problem.** The three most dangerous pieces of this branch are untested:
the `overpaid` branch, the two `delete()` overrides, and the "a change to the
order alone resyncs the status" path. Each of them writes money data. None of
them fails if it breaks.

Also worth knowing: `test_order_with_no_items_has_unpaid_payment_status` only
asserts the field default (`unpaid`), not logic. It will keep passing if every
other status rule breaks.

**The fix.** Four tests. Put them at the end of the file.

```python
def test_overpaid_order_has_overpaid_payment_status() -> None:
    order = make_order()
    add_item(order, "10.00", 1)
    add_payment(order, OrderPayment.Method.PIX, "10.00")
    add_payment(order, OrderPayment.Method.CASH, "5.00")

    order.refresh_from_db()
    assert order.payment_status == Order.PaymentStatus.OVERPAID


def test_deleting_the_only_payment_returns_order_to_unpaid() -> None:
    order = make_order()
    add_item(order, "10.00", 1)
    payment = OrderPayment.objects.create(
        order=order, method=OrderPayment.Method.PIX, amount=Decimal("10.00")
    )
    order.refresh_from_db()
    assert order.payment_status == Order.PaymentStatus.PAID

    payment.delete()

    order.refresh_from_db()
    assert order.payment_status == Order.PaymentStatus.UNPAID
    assert order.total == Decimal("10.00")          # deleting a payment keeps the price


def test_deleting_the_only_item_sets_total_to_zero() -> None:
    order = make_order()
    item = OrderItem.objects.create(
        order=order,
        type=OrderItem.Type.QUICK,
        name="Item",
        unit_price=Decimal("100.00"),
        quantity=1,
    )
    order.refresh_from_db()
    assert order.total == Decimal("100.00")

    item.delete()

    order.refresh_from_db()
    assert order.total == Decimal("0.00")


def test_saving_with_update_fields_still_resyncs_the_order() -> None:
    order = make_order()
    item = OrderItem.objects.create(
        order=order,
        type=OrderItem.Type.QUICK,
        name="Item",
        unit_price=Decimal("10.00"),
        quantity=1,
    )

    item.quantity = 3
    item.save(update_fields=["quantity"])

    order.refresh_from_db()
    assert order.total == Decimal("30.00")
```

Why `refresh_from_db()` before every assert: the order object in memory is a
different Python object from the row in the database. Saving an item updates the
row through *another* instance. Without the refresh you are asserting on a value
that predates the change, and the test proves nothing.

Add the two tests from findings 1 and 2 as well — six in total. Two of them
fail on today's code; the other four pass now and are there so a future change
cannot break them quietly. Run the six against the untouched branch first and
expect exactly two red, or you have copied something wrong.

**Time.** 30 minutes.

---

## Nice to have

### 9. An argument nobody passes

`orders/models.py:144`

**What the code does.** `update_payment_status(save=True)`, and the body does
`if save: self.save(...)`.

**The problem.** `grep -rn "update_payment_status" .` finds three callers, none
of them passing `save`. A `False` call would leave the Python object and the
database row disagreeing, which is a state nobody wants to debug. The parameter
is a choice offered to every future reader, and the answer is always yes.

**The fix.** Delete the parameter and the `if`. The full method is in finding 1.
This also clears one of the five `mypy` errors.

**Time.** 2 minutes, inside finding 1.

---

### 10. Test helpers that drop their arguments

`tests/test_orders_models.py:10-11` and `32-35`

**What the code does.**

```python
def make_order(**kwargs: object) -> Order:
    return Order.objects.create(customer_name="Ana", customer_phone="+551****4321")
```

**The problem.** It accepts keyword arguments and passes none of them on. A test
that writes `make_order(customer_name="Beatriz")` silently gets "Ana", and then
debugs a name that is not the one it wrote. `add_payment(..., amount: float)`
has the second problem: `Decimal(0.1)` is
`0.1000000000000000055511151231257827`, so a money comparison can fail for no
visible reason. Tests pass 5 and 20 today, which happen to be exact in binary.

**The fix.** Two small signature changes, plus updating the two existing calls.

```python
def make_order() -> Order:
    return Order.objects.create(customer_name="Ana", customer_phone="+551****4321")


def add_payment(
    order: Order, payment_type: OrderPayment.Method, amount: str
) -> None:
    OrderPayment.objects.create(
        order=order, method=payment_type, amount=Decimal(amount)
    )
```

Then change the existing calls `add_payment(order, ..., 5)` to `"5.00"` and
`add_payment(order, ..., 20)` to `"20.00"` (lines 115 and 123).

**Time.** 5 minutes.

---

### 11. Every image save re-encodes the file

`orders/models.py:260-263`

**What the code does.** `OrderImage.save()` rebuilds the WebP thumbnail after
every save, unconditionally.

**The problem.** Change an image's `sort_order`, and the original is opened,
decoded and encoded again. Harmless for three photos, wasted work for thirty,
and it hides which field actually matters.

**The fix.**

```python
    def save(self, *args: Any, **kwargs: Any) -> None:
        super().save(*args, **kwargs)
        update_fields = kwargs.get("update_fields")
        if self.img_file and (update_fields is None or "img_file" in update_fields):
            self._build_thumbnail()
```

`update_fields` is `None` for a normal save, which means "all fields" — so the
thumbnail is rebuilt, as today. It is a set of names only when the caller passed
one, and then the rebuild happens only if the file itself is in that set.

**Time.** 5 minutes.

---

### 12. A typo in a message the staff will read

`orders/models.py:104`

```python
{"delivery_address": "An address is required whe we deliver."}
```

**The fix.** "when". While you are there, ask whether this message and the one
at line 109 should be in Portuguese, like every label in the model.

**Time.** 1 minute.

---

## The architecture question, in plain words

This section is for the decision in finding 5, and it is worth ten minutes
because it decides whether the rest of the file stays small.

**What the branch did.** `payment_status` used to be a property: computed on
read, always true, no migration, no maintenance. It is now a column, written by
`update_payment_status()`. A column is a cache — a saved copy of something that
can be recomputed — and a cache needs a rule for when it is refreshed. There is
no such rule here, only four places that each remember to refresh it.

**What that costs, measured.** One migration, four method overrides, three extra
queries per write, findings 1, 2, 3 and 5, and a class of bug that only appears
in data, never in a test that uses `create()`.

**It is not a bad instinct.** Filtering orders by payment status in Postgres is
a real need, and a property cannot be filtered in SQL. The question is whether
the need exists today. Right now nothing filters on it: `OrderAdmin.list_filter`
(`admin.py:37`) holds `status`, `delivery_type` and `created_at`, and no query
in the repo mentions `payment_status`. `db_index=True` is being paid for and
never used.

So three honest options:

**a. Put the property back.** Nothing else needs to change. Delete the column
(one migration), `update_payment_status()`, the four overrides, the admin
column — about 50 lines net. Findings 1, 2, 3, 5 and 6 disappear with them: a
computed value cannot go stale. When a filter is needed later, the column can
come back on the day something queries it. This is the smallest file and the
fewest ways to be wrong.

**b. Keep the column and give it one owner.** Write one method that sets both
derived values, call it from the three write paths that exist, add
`payment_status` to `list_filter` so the index earns its keep, and put the
"no bulk writes on these two models" rule in the docstring (finding 5). Cost:
what is in the file now, plus discipline.

**c. Keep the column and the current spread-out updates.** Defensible only while
the admin is the only thing that writes orders. The README says forms and screens
are coming, so it is a decision with an expiry date.

Whichever you pick, write the reason in the model docstring. The next person
will otherwise reach for the opposite answer, and both answers look reasonable
from inside this file.

**One thing the file gets right, for contrast.** `total` is also derived, and
storing it is correct: every screen needs one number and a report wants to query
it. It survives because it has exactly one writer, `recalculate_total()`. The
difference between the two columns is not derived versus stored. It is one
writer versus four.

**And one limit that is fine for now.** Nothing here runs inside a transaction.
An item is written, then its order's total, in two statements; a failure between
them leaves a stale total. The admin wraps each request in a transaction, so it
cannot happen today. Two people taking payments at the same moment could. When
the second write surface arrives, wrap the pair in `transaction.atomic()` — not
before, because a transaction around every test slows the suite for a risk the
current app cannot produce.

---

## Order to work in

Do the mechanical ones first. They are green or red in a minute and they stop
you from debugging a broken gate while making a decision.

1. **Finding 10** — the two test helpers, in `tests/test_orders_models.py`.
   Every test below passes money as a string, and this is where that is
   handled. 5 minutes.
2. **Finding 4** — the three signatures. 10 minutes. Then `uv run mypy .` is
   clean and stays clean for the rest of the work.
3. **Findings 1, 6 and 9** — one edit to `update_payment_status()` and one line
   out of `OrderPayment.save()`. Do them together; they touch the same lines.
4. **Finding 2** — one word in `orders/admin.py`.
5. **Finding 8** — add the six tests, then run the whole file. Green now, and
   it would have been two red before step 3.
6. **Finding 3** — only if the database has orders. Run the count first.
7. **Finding 7** — the address constraint, plus its migration.
8. **Findings 11 and 12** — the small ones, any time.
9. **The architecture question** — read it, pick a, b or c, tell the team which.

---

## Commands you will run

```bash
cd ~/repos/amoraflow

# the tests for these models only, verbose, stop at the first failure
uv run pytest tests/test_orders_models.py -q -x

# the whole suite, which is what the merge needs to be green
uv run pytest -q

# the type gate: must print "Success: no issues found"
uv run mypy .

# the formatter and linter
uv run ruff check .
uv run ruff format --check .

# after touching Meta.constraints
uv run manage.py makemigrations orders
uv run manage.py migrate
uv run manage.py check
```

If `mypy` reports an error you did not expect, read the code — `[attr-defined]`
usually means the related name is wrong (`items` versus `order_items`),
`[arg-type]` means a `str` where a `Decimal` belongs.

---

## Done when

- [ ] `uv run pytest -q` passes, with six more tests than this branch started
      with.
- [ ] `uv run mypy .` prints `Success: no issues found`.
- [ ] `uv run ruff check .` prints `All checks passed!`.
- [ ] An order with a 0.00 total and a 50.00 payment says `Pago a mais`.
- [ ] Setting a 100% discount in the admin turns an unpaid order into `Pago`
      without touching an item.
- [ ] If the database had orders before this branch, each one shows the status
      its payments say it should.
- [ ] Creating an order by script, with `delivery_type="delivery"` and an empty
      address, is refused by the database.
- [ ] The model docstring says which of a, b or c was chosen, and why.
