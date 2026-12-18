# Tests review — `wip/add-models`

A review of the test suite on branch `wip/add-models` at `db99d5e`.
Written for a junior developer: every technical word is explained the first time.

**Checked on:** 18 December 2026.
**Commands used:** `uv run pytest -q`, `uv run pytest -q --cov --cov-report=term-missing`,
`uv run ruff check .`, `uv run mypy .`, plus small probe tests run outside the repo.
**Database:** the real Postgres on `127.0.0.1:5432` (from `config/settings.py`).

## Where things stand

| Gate | Result |
|------|--------|
| `uv run pytest -q` | **35 passed, 1 failed** (36 tests) |
| `uv run ruff check .` | clean |
| `uv run mypy .` | **9 errors**, all in the two new test files |
| `uv run manage.py makemigrations --check --dry-run` | clean |

Coverage of the models:

| File | Coverage | Big holes |
|------|----------|-----------|
| `orders/models.py` | 84% | `Order.clean()`, `number`, `OrderImage` |
| `customers/models.py` | 93% | nothing critical |
| `products/models.py` | **54%** | `reaches()`, `price_band()`, `kit_using()`, every `clean()` |

The word "coverage" here means: how many lines of code the tests actually run.
A low number does not always mean a bad test suite, but 54% in `products` means half that
model has never been executed by a test.

`docs/models-review-part6.md` still says "22 tests pass" and "mypy is clean". Both are
now false. That file needs a refresh after the tests are fixed.

---

## 1. Must fix

### 1.1 The suite is red: the kit self-reference test expects an error that never comes

`tests/test_products_models.py:160-165`

```python
def test_kit_cannot_contain_itself_as_kitoption_raises_integrityerror() -> None:
    kit_product = create_kit_product(Decimal(10))
    kit_group = create_kitgroup(kit_product)

    with pytest.raises(IntegrityError):
        create_kitoption(kit_group, kit_product)
```

**What happens:** `KitOption` has no database rule against pointing at its own kit. Only
`KitOption.clean()` checks for it, and `objects.create()` never calls `clean()`.
So the row is created and `pytest.raises` fails with `DID NOT RAISE IntegrityError`.

**Why the FixedComponent version passes:** `FixedComponent` has a real check constraint
(`fixedcomponent_not_self`, `products/models.py:205-207`), so the database refuses it and
`IntegrityError` is raised. `KitOption` has no such constraint. A database rule can compare
two columns of the same row, but checking "does this kit contain me" needs a walk over
several rows, and that cannot be a check constraint.

**Fix — test what the code actually promises.** `clean()` refuses the row; call it yourself:

```python
from django.core.exceptions import ValidationError

def test_kit_cannot_contain_itself_as_kitoption() -> None:
    kit_product = create_kit_product(Decimal(10))
    kit_group = create_kitgroup(kit_product)

    option = KitOption(group=kit_group, product=kit_product)
    with pytest.raises(ValidationError):
        option.full_clean()
```

"`full_clean()`" is Django's "run all the model's validation" method. It runs field checks,
`clean()`, and constraint checks. Call it in tests whenever you want to test a `clean()` rule,
because `save()` and `objects.create()` do not call it.

If the team wants the ORM to refuse cycles as well, that is a code change (a service function
or a `save()` override), not a test change. Decide that separately.

### 1.2 Re-saving a phone changes its order (bug, untested)

`customers/models.py:78-82`

```python
def save(self, *args: Any, **kwargs: Any) -> None:
    phone_entries_count: int = self.customer.phones.count()
    if phone_entries_count > 0:
        self.sort_order = phone_entries_count
    super().save(*args, **kwargs)
```

**What happens (proved on Postgres):** create two phones. They get `sort_order` 0 and 1.
Now call `phone1.save()` (for example, after fixing a typo in the number, or editing the
row in the admin). The count is 2, so `phone1.sort_order` becomes 2. The list order flips:

```
before: phone1 (0), phone2 (1)
after:  phone2 (1), phone1 (2)
```

**Fix:** only assign `sort_order` when the row is new.

```python
def save(self, *args: Any, **kwargs: Any) -> None:
    if self._state.adding:
        self.sort_order = self.customer.phones.count()
    super().save(*args, **kwargs)
```

`self._state.adding` is True only for a row that has never been saved. A new row cannot
count itself yet, so the count is exactly the next free index.

**Test to add** (`tests/test_customers_models.py`):

```python
def test_resaving_a_phone_keeps_its_order() -> None:
    customer = make_customer()
    phone_1 = add_customer_phone(customer, make_phone_number("5511963258741"))
    phone_2 = add_customer_phone(customer, make_phone_number("5511987456321"))

    phone_1.save()

    phone_1.refresh_from_db()
    phone_2.refresh_from_db()
    assert phone_1.sort_order == 0
    assert phone_2.sort_order == 1
```

This test fails today. That is the point: it proves the fix.

### 1.3 Delete then add makes two phones share a `sort_order` (bug, untested)

Same method. **What happens (proved on Postgres):**

1. Create phone A (sort 0) and phone B (sort 1).
2. Delete phone A. B still has sort 1.
3. Create phone C. The count is 1, so C gets sort 1 too.

Now B and C both have `sort_order = 1`. `Meta.ordering = ("sort_order",)` has no tie-breaker,
so the database can return them in any order. The assertions at
`tests/test_customers_models.py:71-74` read `customer.phones.all()[0]`, which is now a coin
flip if such data exists.

**Fix:** use the highest existing value plus one, and add `pk` as a tie-breaker.

```python
# customers/models.py
def save(self, *args: Any, **kwargs: Any) -> None:
    if self._state.adding:
        last = self.customer.phones.aggregate(models.Max("sort_order"))["sort_order__max"]
        self.sort_order = 0 if last is None else last + 1
    super().save(*args, **kwargs)
```

```python
# customers/models.py, inside CustomerPhone.Meta
ordering = ("sort_order", "pk")
```

**Test to add:**

```python
def test_adding_phone_after_delete_gets_the_next_order() -> None:
    customer = make_customer()
    phone_1 = add_customer_phone(customer, make_phone_number("5511963258741"))
    phone_2 = add_customer_phone(customer, make_phone_number("5511987456321"))
    phone_1.delete()

    add_customer_phone(customer, make_phone_number("5511911112222"))

    orders = list(customer.phones.values_list("sort_order", flat=True))
    assert orders == [1, 2]      # no duplicates
```

---

## 2. How to improve the tests that already exist

### 2.1 Make mypy pass — use `.get()` instead of `.first()`

`uv run mypy .` reports 9 errors. All have the same cause: `.first()` is typed
`KitGroup | None` (it returns `None` when the query is empty), and the test immediately reads
`.name` on it. mypy strict refuses that. `uv run mypy .` must stay clean — it is one of the
project gates.

```python
# tests/test_products_models.py:140 - before
kit_group = kit.kit_groups.first()
assert kit_group.name == "Test KitGroup"

# after
kit_group = kit.kit_groups.get()
assert kit_group.name == "Test KitGroup"
assert kit_group.options.get().product.type == Product.Type.STANDALONE
```

`get()` raises `DoesNotExist` when there is no row, so it needs no `None` check and the type
is exact. Same fix at `tests/test_customers_models.py:40` and `:46`:

```python
assert customer.phones.get().number == "5511987654321"
```

The other mypy errors are at `tests/test_products_models.py:142-150` (same `.first()` issue,
both `kit_group` and `kit_option`).

### 2.2 Delete the commented-out code in the helper

`tests/test_products_models.py:66-69`:

```python
    # if kit.type != Product.Type.KIT:
    #     raise ValueError("argument 'kit' must be a product of type 'kit'")
    # if product.type != Product.Type.STANDALONE:
    #     raise ValueError("argument 'product' must be a product of type 'standalone'")
```

Commented code is noise. The helper stopped checking types on purpose (so the database
constraint tests can reach the database — that is what makes test 1.1's sibling pass).
Delete the lines. If you want the rule back, write it as a test, not as a comment.

### 2.3 The helper turns a free product into a 10.00 product

`tests/test_products_models.py:17`:

```python
final_price = final_price or Decimal("10.00")
```

`Decimal("0.00")` is falsy, so `create_standalone_product(final_price=Decimal("0.00"))`
silently makes a product that costs 10.00. Any future test about free products would be
wrong and very confusing to debug.

```python
if final_price is None:
    final_price = Decimal("10.00")
```

### 2.4 Assert once, after `refresh_from_db()`

`tests/test_products_models.py:100-123` and `tests/test_customers_models.py:34-55` assert the
same values twice: once on the in-memory object, then again after `refresh_from_db()`.
The second block is the useful one — it proves the value was written to the database.
The first block only proves the object in memory holds what you just set. Keeping the
pre-refresh asserts is not wrong, but it doubles the lines for no extra safety.

```python
def test_creating_customer_normalizes_name() -> None:
    customer = make_customer("José Maçiel Magalhães")

    customer.refresh_from_db()
    assert customer.name_normalized == "jose maciel magalhaes"
```

### 2.5 Expect the database error inside `transaction.atomic()`

When a test catches `IntegrityError` and then runs more queries in the same test, Postgres
refuses them: after an error, the current transaction is "aborted". The new tests do not
query after the error, so they pass, but the next test written in the same style will fail
in a confusing way. Wrap it:

```python
from django.db import IntegrityError, transaction

with pytest.raises(IntegrityError):
    with transaction.atomic():
        FixedComponent.objects.create(kit=kit, product=kit)
```

---

## 3. What else the tests need to cover

Pick by payoff. Each item below has a snippet you can paste and adjust.

### 3.1 Kits: indirect cycles and `reaches()` (highest payoff)

`products/models.py:59-91` walks the whole kit composition to find a cycle. It is the only
guard against A containing B containing A, and no test runs a single line of it (coverage
proves it: lines 65-91 are missed). A probe confirmed the ORM accepts such a cycle today.

```python
from django.core.exceptions import ValidationError

def test_reaches_finds_nested_kit() -> None:
    kit_a = create_kit_product(Decimal(10), name="A")
    kit_b = create_kit_product(Decimal(10), name="B")
    group_b = create_kitgroup(kit_b)
    standalone = create_standalone_product()

    create_kitoption(group_b, standalone)      # B contains standalone
    group_a = create_kitgroup(kit_a)
    create_kitoption(group_a, kit_b)           # A contains B

    assert kit_a.reaches(kit_b) is True
    assert kit_b.reaches(kit_a) is False


def test_indirect_cycle_is_refused_by_full_clean() -> None:
    kit_a = create_kit_product(Decimal(10), name="A")
    kit_b = create_kit_product(Decimal(10), name="B")
    group_a = create_kitgroup(kit_a)

    create_kitoption(group_a, kit_b)           # A contains B

    option = KitOption(group=create_kitgroup(kit_b), product=kit_a)
    with pytest.raises(ValidationError):
        option.full_clean()                    # B would contain A -> cycle
```

### 3.2 Kits: `price_band()` on a kit with fixed parts and a group

`products/models.py:108-130` is the estimated price range. It has a `min_units` /
`max_units` branch and an "average option price" branch, and neither is tested.

```python
def test_price_band_with_fixed_and_one_group() -> None:
    kit = create_kit_product(Decimal("100.00"))
    cheap = create_standalone_product("Cheap", Decimal("10.00"))
    pricey = create_standalone_product("Pricey", Decimal("20.00"))

    add_fixedcomponent(kit, cheap, quantity=2)        # 2 x 10 = 20, always included
    group = create_kitgroup(kit, min_units=1, max_units=2)
    create_kitoption(group, cheap)                    # 10
    create_kitoption(group, pricey)                   # 20  -> average 15

    low, high = kit.price_band
    assert low == Decimal("35.00")                    # 20 + 15 * 1
    assert high == Decimal("50.00")                   # 20 + 15 * 2
```

### 3.3 Kits: `clean()` rules, `kit_using()`, duplicate option

Four small tests, one per rule. All use `full_clean()` because `clean()` is not called by
`objects.create()`.

```python
def test_kit_with_components_cannot_become_standalone() -> None:
    kit = assemble_kit_only_fixedcomponents(1)
    kit.type = Product.Type.STANDALONE

    with pytest.raises(ValidationError):
        kit.full_clean()


def test_kitgroup_needs_a_kit() -> None:
    standalone = create_standalone_product()

    with pytest.raises(ValidationError):
        KitGroup(name="Group", kit=standalone).full_clean()


def test_kitoption_duplicate_is_refused_by_database() -> None:
    kit = create_kit_product(Decimal(10))
    group = create_kitgroup(kit)
    standalone = create_standalone_product()
    create_kitoption(group, standalone)

    with pytest.raises(IntegrityError):
        with transaction.atomic():
            create_kitoption(group, standalone)


def test_kit_using_lists_kits_that_contain_the_product() -> None:
    kit = create_kit_product(Decimal(10))
    standalone = create_standalone_product()
    add_fixedcomponent(kit, standalone)

    assert list(standalone.kit_using()) == [kit]
```

### 3.4 Customers: constraints and `save()` paths

This covers the three database rules in `Customer.Meta.constraints` plus the unique name and
phone rules. Each should raise `IntegrityError` on the database level.

```python
def test_same_normalized_name_is_refused() -> None:
    make_customer("Bob")

    with pytest.raises(IntegrityError):
        with transaction.atomic():
            make_customer("  bob  ")


def test_birth_day_needs_birth_month() -> None:
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            make_customer(birth_day=10)


def test_phone_number_must_be_unique_per_customer() -> None:
    customer = make_customer()
    add_customer_phone(customer)

    with pytest.raises(IntegrityError):
        with transaction.atomic():
            add_customer_phone(customer)
```

### 3.5 Orders: `clean()`, remaining constraints, rounding, `OrderImage`

Coverage shows `orders/models.py` misses lines 103-112 (`clean()`), 118 (`number`),
134, 157 (the error branches) and 305-326 (everything on `OrderImage`).

```python
def test_delivery_order_needs_an_address() -> None:
    order = Order(
        customer_name="Ana",
        customer_phone="+551****9999",
        delivery_type=Order.DeliveryType.DELIVERY,
        delivery_address="",
        status=Order.Status.QUOTE,          # QUOTE so the date rule does not fire first
    )
    with pytest.raises(ValidationError):
        order.full_clean()


def test_active_order_needs_a_delivery_datetime() -> None:
    order = Order(
        customer_name="Ana",
        customer_phone="+551****9999",
        status=Order.Status.IN_PRODUCTION,
    )
    with pytest.raises(ValidationError):
        order.full_clean()


def test_payment_amount_must_be_positive() -> None:
    order = make_order()
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            add_payment(order, OrderPayment.Method.CASH, "0.00")


def test_discount_type_and_value_go_together() -> None:
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            Order.objects.create(
                customer_name="Ana",
                customer_phone="+551****4321",
                discount_type=Order.DiscountType.AMOUNT,
            )


def test_percent_discount_rounds_half_up() -> None:
    order = make_order()
    add_item(order, "10.05", 1)
    add_discount(order, Order.DiscountType.PERCENT, "50")
    order.save()

    order.refresh_from_db()
    assert order.total == Decimal("5.03")   # 5.025 rounded up, not 5.02
```

The rounding test matters: `calculate_total_and_payment_status()` uses `ROUND_HALF_UP`
(`orders/models.py:139-141`). Half-to-even rounding would give 5.02. No current test can
tell the two apart.

For `OrderImage`, the save hook has a guard so that editing `sort_order` does not re-encode
the photo (`orders/models.py:307-311`). Test the guard with a monkeypatch instead of a real
image:

```python
def test_sort_order_save_skips_thumbnail(monkeypatch) -> None:
    order = make_order()
    built: list[int] = []
    monkeypatch.setattr(OrderImage, "_build_thumbnail", lambda self: built.append(1))

    image = OrderImage.objects.create(order=order)          # no image file yet
    image.img_file = "orders/2026/12/photo.jpg"             # pretend one is attached
    image.save(update_fields=["sort_order"])

    assert built == []
```

`monkeypatch` is a pytest fixture that swaps an attribute during one test and restores it
afterwards.

---

## 4. Suggested order of work

About 1 hour total.

1. **Fix the failing test** (section 1.1) — 5 minutes. Suite goes green.
2. **Fix `CustomerPhone.save()` and add 2 tests** (sections 1.2, 1.3) — 15 minutes.
3. **Fix mypy errors and helper cleanups** (section 2) — 10 minutes. All three gates green.
4. **Add kit tests** (3.1, 3.2, 3.3) — 20 minutes. Biggest coverage jump: `products/models.py`
   from 54% to most of the file.
5. **Add customer and order tests** (3.4, 3.5) — 15 minutes.
6. Run all gates:

   ```
   uv run pytest -q
   uv run ruff check .
   uv run mypy .
   uv run manage.py makemigrations --check --dry-run
   ```

## 5. What a good test looks like here

- **One rule per test.** The name says the rule: `test_active_order_needs_a_delivery_datetime`.
- **Assert the database, not the object.** `refresh_from_db()` before the assert. In-memory
  attributes are already changed by the save hook, so reading them proves nothing.
- **Test rules as the code enforces them.** A check constraint gives `IntegrityError`.
  A `clean()` rule needs `full_clean()` and gives `ValidationError`. Do not test a rule the
  code does not have.
- **A test that would pass with the code deleted is not a test.** Ask: "if I broke this
  line, which test fails?" If the answer is "none", the test is decoration.
