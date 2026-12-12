# Models branch — Part 6: what is still open

An audit of `docs/` against the code on `wip/add-models`, made after the redesign in
`docs/order-totals-refresh.md` landed (commit `da933f3`). Parts 4 and 5 listed what to
build; this file says which of those points the code now covers, which it does not, and
whether the ones left are still worth doing.

**Checked on:** 11 December 2026, at `da933f3`.
**Commands used:** `uv run pytest -q`, `uv run mypy .`, `uv run ruff check .`,
`uv run manage.py check`, plus throwaway tests driven against the real models.
**Backend caveat:** nothing listens on `127.0.0.1:5432`, so the model tests were run with a
SQLite settings override. The one failure below is pure Python and would fail on Postgres
identically. Re-run the suite on Postgres before trusting the count.

**The branch is not green.** `pytest` collects 22 tests and
`test_order_with_no_items_has_unpaid_payment_status` fails. Findings 1 and 12 explain why.

---

## 1. Applied — do not redo

| Doc | Item | Where |
|-----|------|-------|
| part 4 | `total` is the items total after the discount | `orders/models.py:120-157` |
| part 4 | `discount_value` field exists, pair constraint | `orders/models.py:56-58`, `:86-92` |
| part 4 | `CATALOG` item needs a product | `orders/models.py:200-203` — verified refused |
| part 4 | duplicate customer names caught in the form | `customers/forms.py:12-20` |
| part 4 | WebP thumbnail, original untouched | `orders/models.py:271-284` |
| part 4 | `Order.Meta.ordering` newest first | `orders/models.py:80-81` |
| part 4 | `__str__` on `KitOption`, `FixedComponent`, `OrderImage` | `products/models.py:185`, `:220`; `orders/models.py:286` |
| part 4 | admin registered for all three apps | `customers/admin.py`, `products/admin.py`, `orders/admin.py` |
| part 4 | migrations generated | `*/migrations/` |
| part 5 | money on a 0.00 order is `overpaid` | verified: 0.00 total + 50.00 payment → `overpaid` |
| part 5 | discount-only edit resyncs the status | verified by the test at `tests/test_orders_models.py:132` |
| part 5 | the sums run once per payment | one aggregate for items, one for payments |
| part 5 | `save=` argument gone | `orders/models.py:120` |
| part 5 | five mypy errors | `uv run mypy .` → clean, 52 files |
| part 5 | option b (column with one owner) | `Order.save()` → `update_totals()` |
| redesign | `save_related` deleted from the admin | `orders/admin.py` has only `save_model` |
| redesign | children reduced to a three-line hook | `orders/models.py:206-214`, `:241-249` |
| part 4 | *(beyond the doc)* unique `(customer, number)` | `customers/models.py:70-72` — part 4 called this "not added" |

Also applied but not as written: part 4 item 5's `clean_name` snippet had no
self-exclusion, so editing a customer would have flagged its own name. The implementation
excludes `self.instance.pk` (`customers/forms.py:15-16`). Keep the implementation.

---

## 2. Still open, and worth doing

### 1. The suite is red: a new order is saved as "Pago"
`orders/models.py:145-147` · 5 minutes

The branch condition reads
`if (total == 0 and paid == 0 and item_count > 0) or total == paid:`.
For a brand-new order — no items, no payments — the second half is true, so `paid` is
stored. Verified: `Order.objects.create(...)` then `refresh_from_db()` → `paid`. Deleting
the last item of an order has the same effect.

`docs/order-totals-refresh.md` §3.2 does not contain that `or`. This is an implementation
slip, not a design change. Replace the branch with the doc's version:
`if total == 0 and paid == 0 and item_count > 0: PAID / elif paid == 0: UNPAID /
elif paid < total: PARTIAL / elif paid == total: PAID / else: OVERPAID`, and delete the
trailing `else: raise ValueError(f"… paid={{paid}}")` — it is unreachable and prints a
literal `{paid}`.

Cost of skipping: every quote and every emptied order reads "Pago", the merge gate stays
red, and part 5 and part 6 disagree about the branch's state.

### 2. `payment_status` has no backfill
`orders/migrations/0002_order_payment_status.py:16` · 5 minutes to check, 20 to fix

The column arrives with `default='unpaid'`, so existing paid orders read "Não Pago" until
something touches them. Part 5 finding 3 is unapplied.

Check first: `uv run manage.py shell -c "from orders.models import Order; print(Order.objects.count())"`.
Zero means skip the migration entirely. The models are new on this branch, so zero is the
likely answer; do not write a data migration for an empty table.

### 3. Business rules still live where nothing runs them
`orders/models.py:98-110` · 20 minutes

Part 5 finding 7 is unapplied. Verified both rows are accepted:
`Order.objects.create(status="in_production")` with no `delivery_datetime`, and
`delivery_type="delivery"` with an empty address.

Only the address rule is expressible in SQL. Add the `order_delivery_needs_address`
constraint from part 5 and keep `clean()` for the message. Leave the delivery-date rule in
`clean()`: `scheduled` is the default status, so a constraint would refuse every new order.

### 4. The risky paths still have no test
`tests/test_orders_models.py` · 30 minutes

Part 5 finding 8 asked for six tests. One exists in an adapted form — the discount resync,
at `tests/test_orders_models.py:132`, driven through `save()` rather than the admin. Missing:
`overpaid`, deleting the only payment, deleting the only item, and
`saving with update_fields`. After finding 1, also add "a new order is unpaid".

Without them, the next refactor of `calculate_total_and_payment_status` can break the
`overpaid` branch or either delete hook and the suite stays green.

Note that four of the existing status tests assert on the in-memory instance, which the
hook has already mutated. Add `order.refresh_from_db()` before those asserts, or deleting
the database write in `update_totals()` would go unnoticed. The totals tests at
`tests/test_orders_models.py:42`, `:52`, `:64` already do this correctly.

### 5. The bulk-write rule is nowhere in the code
`orders/models.py:173`, `:220` · 5 minutes

Part 5 finding 5 is unapplied. Verified: `OrderPayment.objects.bulk_create([...])` leaves
the order `unpaid`. This is not a bug today — nothing in the repo uses bulk writes — but the
gap is invisible to the next reader. Put the one-paragraph docstring from part 5 on
`OrderItem` and `OrderPayment`: those three QuerySet methods skip model methods, so any bulk
path must call `order.update_totals()` once at the end.

### 6. `Order.save()` does hidden work and does not say so
`orders/models.py:166-170`, `:206`, `:241` · 10 minutes

`docs/order-totals-refresh.md` §8 and its "Done when" list require a docstring on `save()`
saying which columns it recomputes and why; §3.4 asks for the same on the children. None
of the three has one. This is the cheapest item in the file and the one a new reader needs
first.

### 7. Test helpers lose their arguments
`tests/test_orders_models.py:10-11`, `:31-34` · 5 minutes

Part 5 finding 10 is unapplied. `make_order(**kwargs: object)` accepts keyword arguments and
passes none of them on, so `make_order(customer_name="Beatriz")` silently creates "Ana".
`add_payment(..., amount: float)` turns `0.1` into a binary float before `Decimal()` sees it.
Change the helper signature to `amount: str` and the two call sites at `:117` and `:126`.

### 8. Every image save re-encodes the photo
`orders/models.py:266-269` · 5 minutes

Part 5 finding 11 is unapplied. Changing an image's `sort_order` re-opens and re-encodes the
original. The same method also raises inside `save()` if the stored file has gone missing,
which turns an admin edit into a 500. Add the `update_fields` guard from part 5; a
`try/except OSError` around the open is the extra line if you want the crash gone too.

### 9. The delivery-address message
`orders/models.py:104` · 2 minutes

Part 5 finding 12: "whe we deliver" → "when". Since this sentence is read in the admin,
write it in Portuguese like every other label in the model — same for the message at
`:109`. One edit, no test.

### 10. Nothing enforces "every customer has a phone"
`customers/models.py:59`, `customers/admin.py:7-9` · 10 minutes

Part 4 item 4 chose the form route; the form does not exist and no formset was added. The
comment at `customers/models.py:59` therefore states a rule no code applies. Two honest
ends:

- enforce it where the admin already edits phones — `min_num = 1` plus
  `validate_min = True` via the `MinOneFormSet` in `admin-registration.md`, trap 2;
- or delete the comment and record the rule as a to-do on the customer form.

The first is ten minutes and makes the comment true.

### 11. The admin has no site chrome
`config/urls.py:24-29` · 2 minutes

`admin-registration.md` step 5 is unapplied: no `site_header`, `site_title` or
`index_title`. Cosmetic, and the only item in that document that is still missing.

### 12. The `payment_status` index is never used
`orders/models.py:63`, `orders/admin.py:37` · 1 minute

`db_index=True` is paid for and no query filters on the column. Part 5 option b says to add
it to `list_filter` so the index earns its keep; that line was never added. One word, and
the admin gains the screen it is going to need anyway.

### 13. Nothing tests customers or products
`tests/` · 20 minutes

Part 4 item 9 asked for three extra tests beyond the order ones. None exist: there is no
`tests/test_customers_models.py` or `tests/test_products_models.py` (22 tests total, 11 for
orders). The three worth having, in order of payoff:

1. `Customer.save()` round-trip — catches a missing `super().save()`, which leaves
   `name_normalized` empty and the unique index meaningless.
2. `Customer._normalize("  José  ") == "jose"`.
3. A kit that contains itself is refused by `KitOption.clean()` — this one fails today, see
   finding 14, so either fix the gap or test what the database actually enforces.

---

## 3. New findings, in none of the existing docs

### 14. A kit cycle can be created with one line
`products/models.py:179-183` · decision needed

`KitOption.clean()` refuses a kit that contains itself, and `FixedComponent` has a
`fixedcomponent_not_self` constraint. Neither runs on `QuerySet.create()`. Verified: create
kits A and B, `KitOption.objects.create(group=<B's group>, product=A)`, then the reverse,
and A reaches B and B reaches A.

The damage is limited: `price_band` and `reaches()` both terminate on cyclic data, so
nothing hangs. What you get is a kit whose composition includes itself and a price band
nobody can explain. A cycle check cannot be a CHECK constraint. The options are a service
function that is the only writer for `KitOption`, or a comment that accepts the risk while
the admin is the only surface. Part 5 finding 5 chose the comment for the analogous order
problem; do the same here for now.

### 15. The code no longer matches the design doc it came from
`orders/models.py:120`, `:159` · 10 minutes

`docs/order-totals-refresh.md` calls the two methods `totals()` and `refresh_totals()`; the
code has `calculate_total_and_payment_status()` and `update_totals()`. The doc is right to
keep one name per idea, and its checklist (`grep -rn "recalculate_total|items_total"`)
assumes its own names. Pick one:

- rename the code — four references, no test touches the names, 10 minutes and the design
  record stays true;
- or patch §3.2, §3.3, §3.4, §4, §7 and §10 of the doc, which is the same 10 minutes spread
  over more places and gives the next reader two vocabularies.

Recommend renaming the code.

### 16. Dead code left by the redesign
`orders/models.py:116-118`, `:145`, `:155` · 5 minutes, minus 8 lines

- `paid_amount` has no caller since the sums moved into
  `calculate_total_and_payment_status()` — three lines and one `SELECT` waiting to be
  called by mistake.
- The `else: raise ValueError(f"… paid={{paid}}")` is unreachable: every int/decimal
  comparison of `paid` and `total` lands in one of the branches above it, and the string
  prints a literal `{paid}` because it is f-string-escaped.
- `paid_status = ""` is assigned before every branch overwrites it.

### 17. The README still says the models do not exist
`README.md:11-12`, `:49`, `:79-81` · 20 minutes, separate task

"Models for customers, products and orders. Those apps are empty placeholders" is false as
of this branch. The README also lists forms, migrations and admin registration as missing.
Not a blocker, but it is the first file a new contributor opens, and right now it describes
a different branch.

---

## 4. Points that no longer make sense to apply

| Doc item | Why not |
|----------|---------|
| part 5 finding 2, the one-word admin fix | Already marked superseded in part 5. `save_related` is deleted and `Order.save()` owns the refresh. |
| part 5 findings 1, 6, 9 as written | The patch versions of `update_payment_status()` no longer exist. Their intent is carried by the rewrite; only finding 1's *behaviour* was tested, and it passes. |
| part 4 item 1, adding `items_total()` and `recalculate_total()` | Those method names are gone on purpose. Do not reintroduce them; see finding 15 for the naming decision. |
| part 4 item 3's reminder to add the constraint | Already in `Meta.constraints` and verified enforced. |
| part 4 item 5's snippet verbatim | Implemented with the self-exclusion fix. Copying the snippet would regress it. |
| part 4's "not added: unique `(customer, number)`" | It was added later (`customers/models.py:70-72`). The doc's closing note is stale. |
| part 5's architecture question (option a vs b vs c) | Answered in practice: the column stays, one owner writes it (option b). The only leftover from option b is the docstring (finding 6) and the `list_filter` line (finding 12). |

Part 5 finding 3 (the backfill) is the one item whose relevance depends on data that may
not exist; it is open in the table above with a check-first instruction rather than dropped.

---

## 5. Corrections to make inside the existing docs

1. `models-review-part5.md` opening claim "All ten tests pass" and the "expect: 10 passed"
   command block are wrong. Eleven tests exist and one fails (finding 1).
2. `models-review-part5.md` finding 3 says a fresh database makes the backfill skippable,
   but nothing in the doc tells you to run the count before writing the migration. Add the
   one-line check.
3. `models-review-part5.md` finding 5 still points at `update_payment_status()`, which no
   longer exists. The rule it asks for is now "call `order.update_totals()` once at the end
   of a bulk write".
4. `order-totals-refresh.md` §3.2's branch structure is correct and the code shipped a
   different branch. Whoever applies finding 1 should state in the doc that the code was
   reconciled, so the two files agree afterwards.
5. `order-totals-refresh.md` "Done when" checklist has three unticked boxes that nobody
   recorded: the `save()` docstring, the manual admin check, and the 0.00 total with a
   50.00 payment check. The last one passes; the docstring does not exist.
6. `admin-registration.md` step 5 is unapplied and its "Done when" box says `/admin/` reads
   AmoraFlow. It does not.

---

## 6. Order to work in

1. **Finding 1** — the branch condition and the unreachable `else`. 5 minutes. The suite
   goes green; everything else is easier to judge afterwards.
2. **Findings 4, 5, 6** — the missing tests, the two docstrings, the bulk rule. 45 minutes,
   one commit. This is where the branch's value is.
3. **Findings 3, 12** — the address constraint with its migration, and `payment_status` in
   `list_filter`. 20 minutes, one migration.
4. **Findings 2, 7, 8, 9** — backfill check, helper signatures, thumbnail guard, message
   text. 15 minutes.
5. **Findings 10, 11, 13** — customer phone rule, admin chrome, the three model tests from
   part 4. 30 minutes.
6. **Findings 14, 15, 16** — the kit-cycle decision, the naming decision, the dead code.
   15 minutes plus one decision each.
7. **Section 5** — correct the four docs so the next reader is not told that `pytest` is
   green. 15 minutes.
8. **Finding 17** — the README. Separate task, after the branch merges.

Total for items 1 to 7: about two hours, of which thirty minutes are two decisions
(kit cycles, method names). Item 8 is the only one that can wait for the merge.

---

## 7. Done when

- [ ] `uv run pytest -q` is green on Postgres.
- [ ] A new order reads "Não Pago", and so does an order whose last item was deleted.
- [ ] A delivery order with an empty address is refused by the database.
- [ ] `Order.save()`, `OrderItem` and `OrderPayment` each carry the one-paragraph docstring.
- [ ] `tests/` has a test for `overpaid`, both delete hooks, `update_fields`, and
      `Customer.save()`.
- [ ] `grep -rn "recalculate_total\|items_total\|update_payment_status\|paid_amount" orders/`
      prints nothing.
- [ ] The four documents in `docs/` no longer claim a green suite, ten tests, or methods
      that do not exist.
