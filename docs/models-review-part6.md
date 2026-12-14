# Models branch — Part 6: what is still open

An audit of `docs/` against the code on `wip/add-models`. This is the third pass: the first
was written at `da933f3`, commit `6860820` closed two of its findings, and the second pass at
`1939875` re-checked the rest. This revision re-measured every claim on `1939875`, with
Postgres up for the first time. Every claim below was checked against the code as it stands,
not against the documents.

**Checked on:** 13 December 2026, at `1939875` (`wip/add-models`, clean tree apart from this
file).
**Commands used:** `uv run pytest -q`, `uv run pytest -q --no-migrations`, `uv run mypy .`,
`uv run ruff check .`, `uv run ruff format --check .`, `uv run manage.py check`,
`uv run manage.py makemigrations --check --dry-run`, plus throwaway tests driven against the
real models.
**Backend:** Postgres on `127.0.0.1:5432` was running for this pass, so nothing here depends
on a SQLite override any more. Both `pytest` runs are green on Postgres.

**Where the branch stands:** 22 tests pass on Postgres, with and without `--no-migrations`;
`mypy` is clean over 52 files, `ruff check` is clean, `manage.py check` is clean. Two gates
are red: `makemigrations --check` (finding 1) and `ruff format --check` (finding 18).

---

## 0. Closed since the first pass

| Old # | Item | Closed by |
|-------|------|-----------|
| 1 | A new order was stored as "Pago" | `6860820`. Verified: a new order reads `unpaid`, and so does an order whose last item is deleted. |
| 3 | `clean()` had no database backstop for the delivery address | Half closed by `6860820`: the constraint is in `Meta`, the migration is missing. That gap is finding 1. |
| 16 | The `raise ValueError` printed a literal `{paid}` | `6860820` interpolates it. The branch it sits in is still unreachable; that part moved to finding 16. |

Old numbers 2 and 4 to 15 and 17 are unchanged in substance, and they keep their old numbers
below, so a reference from the previous pass still points at the right finding. Only old 3
moved: its address half is now finding 1, and what is left is the delivery-date rule.

---

## 1. Applied — do not redo

| Doc | Item | Where |
|-----|------|-------|
| part 4 | `total` is the items total after the discount | `orders/models.py:124-165` |
| part 4 | `discount_value` field exists, pair constraint | `orders/models.py:56-58`, `:86-92` |
| part 4 | `CATALOG` item needs a product | `orders/models.py:208-211` — verified refused |
| part 4 | duplicate customer names caught in the form | `customers/forms.py:12-20` |
| part 4 | WebP thumbnail, original untouched | `orders/models.py:279-292` |
| part 4 | `Order.Meta.ordering` newest first | `orders/models.py:80-81` |
| part 4 | `__str__` on `KitOption`, `FixedComponent`, `OrderImage` | `products/models.py:185`, `:220`; `orders/models.py:294` |
| part 4 | admin registered for all three apps | `customers/admin.py`, `products/admin.py`, `orders/admin.py` |
| part 4 | migrations generated | `*/migrations/` — except the newest constraint, finding 1 |
| part 4 | *(beyond the doc)* unique `(customer, number)` | `customers/models.py:70-72` — part 4 called this "not added" |
| part 5 | money on a 0.00 order is `overpaid` | verified: 0.00 total + 50.00 payment → `overpaid` |
| part 5 | discount-only edit resyncs the status | test at `tests/test_orders_models.py:132` |
| part 5 | the sums run once per payment | one aggregate for items, one for payments |
| part 5 | the `save=` parameter is gone | it went with `update_payment_status()`; `calculate_total_and_payment_status()` at `orders/models.py:124-165` writes nothing and takes no flag |
| part 5 | five mypy errors | `uv run mypy .` → clean, 52 files |
| part 5 | option b (column with one owner) | `Order.save()` → `update_totals()` |
| redesign | `save_related` deleted from the admin | `orders/admin.py` has only `save_model` |
| redesign | children reduced to a three-line hook | `orders/models.py:214-222`, `:249-257` |
| part 6 v1 | new order is `unpaid`; last-item delete is `unpaid` | `orders/models.py:150-152` |
| part 6 v1 | delivery without an address refused by the model | `orders/models.py:93-96` — in `Meta` only, see finding 1 |

Also applied but not as written: part 4 item 5's `clean_name` snippet had no self-exclusion,
so editing a customer would flag its own name. The implementation excludes `self.instance.pk`
(`customers/forms.py:15-16`). Keep the implementation.

---

## 2. Open findings

### 1. The new constraint has no migration

- [x] Done

`orders/models.py:93-96` · 5 minutes · **must fix**

`order_delivery_needs_address` was added to `Meta.constraints` and committed without a
migration. Four measured consequences:

- `uv run manage.py makemigrations --check --dry-run` prints
  `Migrations for 'orders': orders/migrations/0003_order_order_delivery_needs_address.py
  + Create constraint order_delivery_needs_address on model order`. The next person to run
  `migrate` inherits an unrecorded schema change.
- Against a test database built from the migrations, a probe creating
  `delivery_type="delivery"` with `delivery_address=""` succeeds and stores the row. The same
  probe against a schema built from the models (`pytest --no-migrations`) raises
  `IntegrityError: new row for relation "orders_order" violates check constraint
  "order_delivery_needs_address"`. So the rule exists only in the models file.
- This machine's `amoraflow` database has no tables at all yet — `Order.objects.count()`
  raises `ProgrammingError: relation "orders_order" does not exist`. The first real `migrate`
  will therefore build the orders table without the rule, and nothing will ever correct it.
- No test would catch it either way: the 22 pass with and without `--no-migrations` because
  none of them creates a delivery order with a blank address. The rule is unenforced and
  untested at the same time, which is the same shape as the bug that shipped in the previous
  commit.

Fix: `uv run manage.py makemigrations orders`, commit `0003_…`. Then add
`makemigrations --check --dry-run` to every command block that lists the gates. A model change
with no migration passes every gate the repo currently has.

### 2. `payment_status` has no backfill

- [x] Not Important

`orders/migrations/0002_order_payment_status.py:16` · 5 minutes to check, 20 to fix

The column arrives with `default='unpaid'`, so existing paid orders read "Não Pago" until
something touches them. Part 5 finding 3, still unapplied.

Checked on this machine: `uv run manage.py shell -c "from orders.models import Order;
print(Order.objects.count())"` raises `ProgrammingError: relation "orders_order" does not
exist`, because `migrate` has never run against the local `amoraflow` database. There is no
row to backfill here, so skip the data migration for this machine. Run the same command
against any database that has been migrated before deciding there; the check takes a minute
and a wrong answer rewrites money.

### 3. The delivery-date rule still has no backstop

- forms don't exist ye. They're out of scope right now

`orders/models.py:111-114` · 5 minutes

Part 5 finding 7 asked for two things. The address half is done, pending finding 1's
migration. The date half is still a sentence in `clean()` that nothing runs: verified,
`Order.objects.create(status="in_production")` with no `delivery_datetime` is accepted.

It cannot become a constraint — `scheduled` is the default status, so a CHECK would refuse
every new order. The stated plan is a form rule, and `orders/` has no form at all (there is no
`orders/forms.py`). Keep the rule where it is and add the two-line comment part 4 item 2 asked
for, saying that a script creating orders must call `full_clean()` first. Without it, the next
reader assumes the model protects a rule it does not.

### 4. The risky paths still have no test

- [x] Done 1, 2, 3, 4, 5

`tests/test_orders_models.py` · 30 minutes

Part 5 asks for six tests across findings 1, 2 and 8 — one each in 1 and 2, four in 8. One
exists in adapted form: the discount resync from finding 2, at
`tests/test_orders_models.py:132`, driven through `save()` rather than the admin. Missing:
finding 1's `test_zero_total_order_that_still_takes_money_is_overpaid`, all four of finding 8's
(`overpaid`, deleting the only payment, deleting the only item, saving with `update_fields`),
and a new-order-is-`unpaid` test that this audit adds. The last is current behaviour, and the
previous commit exists because nothing tested it.

Note that part 5's own count is wrong too: finding 8 says "Four tests" and part 5's opening
says "All ten tests pass" — the file has eleven now, and five of the six it asks for are still
absent.

Without them, the next refactor of `calculate_total_and_payment_status()` can break the
`overpaid` branch or either delete hook and the suite stays green.

All five existing status tests assert on the in-memory instance, which the hook has already
mutated. Measured: with `QuerySet.update()` stubbed to do nothing — that is, with the database
write in `update_totals()` removed — the free-items (expects `paid`), partial and
full-payment (expects `paid`) tests still pass, because they read the attributes
`update_totals()` set. The two tests that expect `unpaid` pass too, because `unpaid` is also
the column default. So no status test would notice the write disappearing.

Add `order.refresh_from_db()` before those five asserts. That is necessary and not sufficient:
the two cases expecting `unpaid` still cannot fail when the write is gone, because the default
is the same value. Only the free-items, partial and full-payment cases can catch it. The
totals tests at `tests/test_orders_models.py:42`, `:52`, `:64`, `:76`, `:88` already do this
correctly.

### 5. The bulk-write rule is nowhere in the code

`orders/models.py:181`, `:228` · 5 minutes

Part 5 finding 5 is unapplied. Verified: `OrderPayment.objects.bulk_create([...])` leaves the
order `unpaid`. This is not a bug today — nothing in the repo uses bulk writes — but the gap
is invisible to the next reader. Put the one-paragraph docstring from part 5 on `OrderItem`
and `OrderPayment`: those three QuerySet methods skip model methods, so any bulk path must
call `order.update_totals()` once at the end.

### 6. `Order.save()` does hidden work and does not say so

- [x] Done

`orders/models.py:174-178`, `:214`, `:249` · 10 minutes

`docs/order-totals-refresh.md` §8 and its "Done when" list (§10) both require a docstring on
`save()` saying which columns it recomputes and why. It does not exist — there is not a single
`"""` in `orders/models.py`. This is the cheapest item in the file and the one a new reader
needs first: `save()` is now three queries and two columns more than a row write.

The children are a judgement call, not a doc requirement: §3.4 shows their three-line bodies
and asks for no docstring. Adding one to each is still right — the hook is invisible at the
call site — but say so as this audit's addition, not as something the design record asked for.

### 7. Test helpers lose their arguments

- [x] Done

`tests/test_orders_models.py:10-11`, `:31-34` · 5 minutes

Part 5 finding 10 is unapplied. `make_order(**kwargs: object)` accepts keyword arguments and
passes none of them on, so `make_order(customer_name="Beatriz")` silently creates "Ana".
`add_payment(..., amount: float)` turns the decimal into a binary float before `Decimal()`
sees it. Measured: `add_payment(order, ..., 2.675)` stores `2.67`, while the same amount
passed as the string `"2.675"` stores `2.68` — `Decimal(2.675)` is
`2.674999999999999822…`, so Postgres rounds it down a cent. Change the helper signature to
`amount: str` and the two call sites at `:117` and `:126`. The signature has to change first:
handing a string to the current `float` annotation is a mypy error.

### 8. Every image save re-encodes the photo

- [x] Done

`orders/models.py:274-277` · 5 minutes

Part 5 finding 11 is unapplied. Changing an image's `sort_order` re-opens and re-encodes the
original. Measured, twice:

- Saving the same image again with `update_fields=["sort_order"]` writes a second thumbnail
  to storage — `photo_thumb.webp` becomes `photo_thumb_EPdn0FO.webp`, because
  `thumbnail.save(..., save=False)` never overwrites an existing name. Each such save adds a
  file that nothing deletes.
- With the stored original removed, `save()` raises `FileNotFoundError: … media/orders/2026/
  12/photo.jpg`, so an admin edit becomes a 500.

Add the `update_fields` guard from part 5; a `try/except OSError` around the open is the extra
line if you want the crash gone too.

### 9. The messages the staff will read

- [x] Done

`orders/models.py:108`, `:113` · 2 minutes

Part 5 finding 12: "whe we deliver" → "when". Both messages are in English while every other
label in the model is in Portuguese, and the admin is the only surface that shows them. One
edit, no test.

Related, one sentence: `clean()`'s address check now duplicates the constraint at `:93-96`.
Measured: `full_clean()` on a delivery order with a blank address reports **one** error —
`{'delivery_address': ['An address is required whe we deliver.']}` — not two. Django runs the
constraint check after `clean()` but excludes any field that already failed
(`django/db/models/base.py:1735-1740`), so the friendly message wins and the generic
"Constraint … is violated" never appears beside it. Keep the duplication: the constraint is
the backstop for writes that skip `full_clean()`, the message is for humans. Just expect one
message, not two.

### 10. Nothing enforces "every customer has a phone"

`customers/models.py:59`, `customers/admin.py:7-9` · 10 minutes

Part 4 item 4 chose the form route, and the form that exists does not carry it: `CustomerForm`
(`customers/forms.py`) has name and birth fields only, no phone, and the admin inline is
`CustomerPhoneInline` with `extra = 1` and no minimum. The comment at `customers/models.py:59`
therefore states a rule no code applies. Two honest ends:

- enforce it where the admin already edits phones — `min_num = 1` plus `validate_min = True`
  via the `MinOneFormSet` in `admin-registration.md`, trap 2;
- or delete the comment and record the rule as a to-do on the customer form.

The first is ten minutes and makes the comment true.

### 11. The admin has no site chrome

- [x] Done

`config/urls.py:24-29` · 2 minutes

`admin-registration.md` step 5 is unapplied: no `site_header`, `site_title` or `index_title`.
Cosmetic, and the only item in that document that is still *missing*. The document is also
stale in the other direction: its step 3 still prints a `save_related()` that calls
`recalculate_total()` on the order, and both were deleted on purpose (see §3 and finding 15).
So `admin-registration.md` needs a step added and a step corrected — see §4.

### 12. The `payment_status` index is never used

`orders/models.py:63`, `orders/admin.py:37` · 1 minute

`db_index=True` is paid for and no query filters on the column. Part 5 option b says to add it
to `list_filter` so the index earns its keep; that line was never added. One word, and the
admin gains the screen it is going to need anyway.

### 13. Nothing tests customers or products

`tests/` · 20 minutes

Part 4 item 9 asked for three extra tests beyond the order ones. None exist: there is no
`tests/test_customers_models.py` or `tests/test_products_models.py` (22 tests total, 11 for
orders). The three worth having, in order of payoff:

1. `Customer.save()` round-trip — catches a missing `super().save()`, which leaves
   `name_normalized` empty and the unique index meaningless.
2. `Customer._normalize("  José  ") == "jose"`.
3. A kit that contains itself is refused when `full_clean()` runs — but nothing in the ORM
   calls it, so a test written with `.create()` fails today; see finding 14. Either fix the
   gap or test what the database actually enforces.

### 14. A kit cycle can be created with one line

`products/models.py:179-183` · decision needed

`KitOption.clean()` already does the full job on paper: at `:182` it refuses a product equal
to the kit **or** one that `Product.reaches()` the kit, and `reaches()` walks the whole
composition (`products/models.py:59-91`). `FixedComponent` has both the same `reaches()` check
in `clean()` and a `fixedcomponent_not_self` constraint. The gap is that `QuerySet.create()`
and `save()` never call `clean()`. Measured: create kits A and B, then
`KitOption.objects.create(group=<B's group>, product=A)` and the reverse; afterwards
`A.reaches(B)` and `B.reaches(A)` are both `True`.

So the rule is written and enforced nowhere but the admin. That makes it a smaller job than it
looks — a `full_clean()` call, or one service function — but it is still a decision.

The damage is limited: `price_band` and `reaches()` both terminate on cyclic data, so nothing
hangs. What you get is a kit whose composition includes itself and a price band nobody can
explain. A cycle check cannot be a CHECK constraint. The options are a service function that
is the only writer for `KitOption`, or a comment that accepts the risk while the admin is the
only surface. Part 5 finding 5 chose the comment for the analogous order problem; do the same
here for now.

### 15. The code no longer matches the design doc it came from

- [x] The code is the final word, the doc is should follow it.

`orders/models.py:124`, `:167` · 10 minutes

`docs/order-totals-refresh.md` calls the two methods `totals()` and `refresh_totals()`; the
code has `calculate_total_and_payment_status()` and `update_totals()`. The doc is right to
keep one name per idea, and its checklist (`grep -rn "recalculate_total|items_total"`) assumes
its own names. Pick one:

- rename the code — eight occurrences on eight lines, all in `orders/models.py` (two
  definitions, six call sites), and nothing outside that file refers to either name, 10
  minutes, and the design record stays true;
- or patch §3.2, §3.3, §3.4, §4, §7 and §10 of the doc, which is the same 10 minutes spread
  over more places and gives the next reader two vocabularies.

Recommend renaming the code. Two smaller differences came with it: §3.2's `totals()` has no
branch for an unhandled `discount_type` (the code raises `ValueError` at `:137-141`), and
§3.2 gives `totals()` a docstring the code does not have. The branch shape differs too: §3.2
ends `elif paid == total: PAID / else: OVERPAID`, while the code folds that pair into
`(total > 0 and total == paid)` on the first `if`, guarded by `total > 0` so the 0.00 case
still reaches `overpaid`. The behaviour matches for every case checked; the shape does not, so
a reader comparing the two files has to prove that themselves.

### 16. Dead code left by the redesign

- [x] Mostly fixed. I want to keep the `else` path as a precaution.

`orders/models.py:120-122`, `:149`, `:160-163` · 5 minutes, minus 10 lines

- `paid_amount` has no caller since the sums moved into
  `calculate_total_and_payment_status()` — three lines and one `SELECT` waiting to be called by mistake.
- The `else: raise ValueError(...)` after the status chain is unreachable: every ordering of
  `paid` and `total` falls into a branch above it. It also reports `payment_status=''`,
  because that is what the local still holds there.
- `paid_status = ""` is assigned before every path overwrites it.

Deleting all three is safe. Verified in a scratch worktree at `1939875`: with `paid_amount`,
`paid_status = ""` and the `else: raise ValueError` all removed, 22 tests pass and `mypy` is
still clean over 52 files, so no gate in this repo needs them.

One caveat if you delete the unreachable `else` as well. `paid_status` is then assigned only
inside the `if`/`elif` chain, which a type checker cannot prove is exhaustive: pyright reports
`"paid_status" is possibly unbound` on the `return`. mypy strict does not check that, which is
why the gate stays green. Making the last branch `else:` instead of `elif paid > total:` — the
same behaviour, since nothing else can reach it — removes both the pre-assignment and the
complaint.

### 17. The README still says the models do not exist

- [x] Not in the scope right this moment.

`README.md:11-12`, `:49`, `:79-81` · 20 minutes, separate task

"Models for customers, products and orders. Those apps are empty placeholders" is false as of
this branch. The layout block says the same thing in its own words — `README.md:79-81` still
describes `customers/`, `products/` and `orders/` as "List view, URL, templates; no models" —
and the "What is missing" list at `:47-56` still asks for forms, which `customers/forms.py`
now provides. That list says nothing about migrations or admin registration, which are the
two things that *are* now missing. Not a blocker, but it is the first file a new contributor
opens, and right now it describes a different branch.

### 18. `ruff format --check .` fails on the docs

`docs/admin-registration.md:296`, `docs/models-review-part4.md:58`,
`docs/models-review-part5.md:95`, `docs/order-totals-refresh.md:109` · 2 minutes

Ruff 0.17 formats the Python inside Markdown fences. It wants those four snippets dedented to
module level, and they are indented on purpose — they are pasted inside a class body. So the
gate part 5 tells the reader to run can never be green while the docs contain indented code.

Pick one job for `ruff format`: code, or docs. No `.py` file fails this gate, and the
pre-commit hook only runs on `types: [python]`, so the docs are not covered there — and on top
of that every hook in `.pre-commit-config.yaml` short-circuits to success on a `wip/*` branch
(`[[ "$(git rev-parse --abbrev-ref HEAD)" == wip/* ]] || uv run …`), which is this branch. So
none of the three gates has been running on the way in. Add
`extend-exclude = ["docs"]` beside the existing migration exclusion in `[tool.ruff]` and the
gate means something again. Reformatting the snippets is the other option, and it costs the
docs their paste-into-class accuracy.

---

## 3. Points that no longer make sense to apply

| Doc item | Why not |
|----------|---------|
| part 5 finding 2, the one-word admin fix | Already marked superseded in part 5. `save_related` is deleted and `Order.save()` owns the refresh. |
| part 5 findings 1, 6, 9 as written | The patch versions of `update_payment_status()` no longer exist. Their intent is carried by the rewrite. |
| part 5 finding 7's address half | Done by the constraint at `:93-96`; only its migration is missing (finding 1). |
| part 4 item 1, adding `items_total()` and `recalculate_total()` | Those method names are gone on purpose. Do not reintroduce them; see finding 15. |
| part 4 item 3's `orderitem_catalog_needs_product` | Done and already migrated, unlike the delivery-address constraint. Measured on the migrated schema: a `CATALOG` item with `product=None` raises `IntegrityError … violates check constraint "orderitem_catalog_needs_product"`. Nothing left to do. |
| part 4 item 5's snippet verbatim | Implemented with the self-exclusion fix. Copying the snippet would regress it. |
| part 4's "not added: unique `(customer, number)`" | Added later (`customers/models.py:70-72`). The doc's closing note is stale. |
| part 5's architecture question (a vs b vs c) | Answered in practice: the column stays, one owner writes it (option b). Left over from option b: the docstring (finding 6) and the `list_filter` line (finding 12). |
| `admin-registration.md` step 3's `save_related()` | It calls `recalculate_total()`, which no longer exists, and `Order.save()` now owns the refresh. Delete the method from the snippet instead of adding it. |

Finding 2 (the backfill) is the one item whose relevance depends on data that may not exist.
This pass answered it for this machine — the local database has no tables at all — so it can
be closed here; the check still has to be run wherever a migrated database does exist.

---

## 4. Corrections to make inside the existing docs

1. `models-review-part5.md` opening claim "All ten tests pass" and the "expect: 10 passed"
   command block are both wrong. Eleven tests live in `tests/test_orders_models.py` and all
   pass.
2. `models-review-part5.md` finding 3 already tells the reader to run the count before writing
   the backfill, so it needs no correction. The missing thing was the answer, not the
   instruction — this pass ran it: see finding 2.
3. `models-review-part5.md` finding 5 still points at `update_payment_status()`, which no
   longer exists. The rule it asks for is now "call `order.update_totals()` once at the end of
   a bulk write".
4. `models-review-part5.md` finding 7 is half done. Mark the address half as applied by
   `6860820` plus finding 1's migration, and keep the date half open.
5. `order-totals-refresh.md` §10 "Done when" is mostly unticked, and the boxes fall into three
   kinds. **Already true, just unrecorded:** no `save_related` in `admin.py`, mypy and ruff
   clean, and a 0.00 total with a 50.00 payment showing "Pago a mais" (measured). **False as
   written:** the two method names, the grep for the old names (`paid_amount` is still in
   `orders/models.py`), "the same four-line `save()` and four-line `delete()`" (they are three
   and five lines), the named test (`test_discount_change_on_the_order_alone_resyncs` does not
   exist; the file has `test_discount_change_on_the_order_resyncs`), and the `save()`
   docstring. **Needing a human:** the manual admin check. Tick the first group, and point the
   second at findings 6, 15 and 16.
6. `admin-registration.md` is both short and stale. Step 5 is unapplied: its own "Tick when:
   `/admin/` says AmoraFlow instead of 'Django administration'" is the promise, and the
   document's Done-when list never mentions the chrome at all. Step 3, meanwhile, still prints
   a `save_related()` that calls `recalculate_total()`, and both were deleted on purpose.
   Remove that method and the two bullets justifying it, or the next reader reintroduces a
   second writer of `total`.
7. Every command block that lists the gates should gain
   `uv run manage.py makemigrations --check --dry-run`. `grep -rn "makemigrations --check"
   docs/` matches this file and nothing else, so finding 1 shipped because that gate appears
   in no list. The `wip/*` short-circuit in `.pre-commit-config.yaml` means pre-commit will not
   catch it either.

---

## 5. Order to work in

1. **Finding 1** — generate and commit the migration, then run `makemigrations --check`. 5
   minutes. The model and the database start agreeing again.
2. **Findings 4, 5, 6** — the missing tests, the `save()` docstring, the bulk rule. 45
   minutes, one commit. This is where the branch's value is.
3. **Findings 7, 8, 9, 12** — helper signatures, thumbnail guard, message text, `list_filter`.
   15 minutes.
4. **Findings 10, 11, 13** — customer phone rule, admin chrome, the three model tests from
   part 4. 30 minutes.
5. **Findings 14, 15, 16** — the kit-cycle decision, the naming decision, the dead code. 15
   minutes plus one decision each.
6. **Finding 18 and §4** — the docs. 20 minutes.
7. **Finding 2** — close it. The count is done for this machine and there is nothing to
   backfill; run the same one-liner on any database that has been migrated. 1 minute.
8. **Finding 17** — the README. After the branch merges.

Total for items 1 to 7: about two hours, of which thirty minutes are two decisions (kit
cycles, method names).

---

## 6. Done when

- [x] `uv run pytest -q` is green on Postgres, not only on SQLite. Measured 13 December 2026:
      22 passed with and without `--no-migrations`, against `127.0.0.1:5432`.
- [ ] `uv run manage.py makemigrations --check --dry-run` prints nothing.
- [ ] A delivery order with an empty address is refused by the database, not only by a schema
      built from the models.
- [x] A new order reads "Não Pago", and so does an order whose last item was deleted.
      Measured 13 December 2026: `unpaid` → `unpaid` across the last-item delete.
- [ ] `Order.save()` carries the `save()` docstring §8 requires, and `OrderItem` /
      `OrderPayment` carry the same note (this audit's addition, not the doc's).
- [ ] `tests/` has a test for `overpaid`, both delete hooks, `update_fields`, and
      `Customer.save()`.
- [ ] `grep -rn "recalculate_total\|items_total\|update_payment_status\|paid_amount" orders/`
      prints nothing.
- [ ] The four documents in `docs/` no longer claim ten tests or methods that do not exist, and
      `ruff format --check .` passes — or `docs/` is excluded from it.
