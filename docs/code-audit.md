# AmoraFlow — Code Audit

- **Date:** 2026-11-30
- **Commit audited:** `c537993` (branch `wip/first-screens`)
- **Scope:** the whole repository — Python, templates, build config, design tokens, compiled CSS
- **Load assumed:** one small business, a handful of staff using the app at the same time,
  served by gunicorn with Postgres. Not a public storefront. So this audit cares much more
  about "is it correct" than "does it handle 10,000 users".

Every finding below has the same four parts:

| Part | Meaning |
| --- | --- |
| **Where** | The file and line, so you can jump straight there. |
| **What's happening** | The code and what it actually does today. |
| **Why it matters** | The real-world consequence, in plain words. |
| **The fix** | The smallest change that solves it. Copy-paste ready where possible. |

Numbers match the original audit report, so "fix 3" means finding 3 here.

Severity:

- **Must fix** — a bug or a security hole that will bite now, or on the first deploy.
- **Should fix** — risky code without a test, real breakage in a screen, code that should not exist.
- **Nice to have** — small clean-ups and one-line improvements.

---

## Summary

| # | Severity | Finding | Where |
| --- | --- | --- | --- |
| 1 | Must fix | HTMX and Alpine never load | `templates/base.html:14-15` |
| 2 | Must fix | Debug on in code, allowed hosts empty | `config/settings.py:33,39` |
| 3 | Should fix | Icon tag drops a space, emits empty classes | `config/templatetags/icons.py:26-28` |
| 4 | Should fix | Empty state is one viewport tall inside a viewport-tall page | `templates/lists/_empty-list.html:1` |
| 5 | Should fix | `empty_list_icon` block can never be overridden | `templates/lists/_empty-list.html:5` |
| 6 | Should fix | Non-empty list renders nothing | `templates/lists/_base.html:11-14` |
| 7 | Should fix | `MAILERS` is not a Django setting | `config/settings.py:151-155` |
| 8 | Should fix | Four copy-pasted header buttons, no accessible names | `templates/lists/_header.html:17-40` |
| 9 | Should fix | No tests; the only real logic is untested | `*/tests.py`, `tests/` |
| 10 | Should fix | mypy strict is configured and fails | `pyproject.toml:27-29`, `.pre-commit-config.yaml` |
| 11 | Nice to have | Page title starts with a stray `\|` | `templates/base.html:10` |
| 12 | Nice to have | Back arrow links to the current page | `templates/lists/_header.html:3` |
| 13 | Nice to have | App-name context processor is unused | `config/context_processors.py` |
| 14 | Nice to have | `design/tokens.json` is never read | `design/tokens.json` |
| 15 | Nice to have | Committed CSS is stale | `static/css/app.css` |
| 16 | Nice to have | Python floor pinned to a patch release | `pyproject.toml:3` |
| 17 | Nice to have | Two dependencies for models that do not exist | `pyproject.toml:6-13` |

---

## Must fix

### 1. HTMX and Alpine never load

**Where:** `templates/base.html:14-15`

**What's happening:** The two script tags look like this:

```django
<script src="{% static 'vendor/htmx.min.js' %} defer"></script>
<script src="{% static 'vendor/alpine.min.js' %} defer"></script>
```

The word `defer` is *inside* the `src` attribute value, because the closing quote comes
after it. Django renders exactly what you wrote. This is the real output, taken by
rendering the list screen:

```html
<script src="/static/vendor/htmx.min.js defer"></script>
<script src="/static/vendor/alpine.min.js defer"></script>
```

So the browser requests a file literally named `htmx.min.js defer` (the space becomes `%20`
in the URL). No such file exists, so the server answers **404** — "not found". Neither
library is ever loaded. And because there is no real `defer` attribute either, nothing
would wait for the page if the file *did* load.

**Why it matters:** Every HTMX feature in this branch — the date picker firing `hx-get`,
list rows loading in place, filters — will silently do nothing. Worse, it will look like
*your* template code is wrong, and you will debug the wrong file for an hour.

**The fix:** Close the quote before `defer`:

```django
<script src="{% static 'vendor/htmx.min.js' %}" defer></script>
<script src="{% static 'vendor/alpine.min.js' %}" defer></script>
```

**How to check:** Load any page in the browser, open DevTools → Network, and confirm both
files return 200. Or search the rendered HTML for `"%}"`. If `defer` appears before the
closing quote, it is still broken.

---

### 2. Debug mode is on in code and allowed hosts is empty

**Where:** `config/settings.py:33,39`

**What's happening:**

```python
DEBUG = True
...
ALLOWED_HOSTS = []
```

`DEBUG = True` is Django's development mode: friendly error pages, full tracebacks, all
settings visible on an error page. `ALLOWED_HOSTS` is the list of domain names Django will
answer to.

**Why it matters:** Two opposite failures, depending on what someone does first:

- Deploy as it is, and anyone who triggers an error sees your settings, your SQL and your
  file paths. That is a security hole, not an inconvenience.
- Set `DEBUG = False` and leave `ALLOWED_HOSTS` empty, and Django rejects **every** request
  with `400 Bad Request`. The site is dead.

The repo already has `gunicorn` in its dependencies and a compose file that mentions
production, so this is a deploy-time landmine, not a theoretical worry.

**The fix:** Read both from the environment, so development stays convenient and production
is controlled by configuration. `.env.example` already sets the pattern.

```python
DEBUG = os.environ.get("DJANGO_DEBUG") == "1"

_hosts = os.environ.get("ALLOWED_HOSTS", "")
ALLOWED_HOSTS = [host.strip() for host in _hosts.split(",") if host.strip()]
```

Then in your local `.env`:

```
DJANGO_DEBUG=1
```

And on the server, `DJANGO_DEBUG` unset (or `0`) and:

```
ALLOWED_HOSTS=amoraflow.example.com
```

**How to check:** `DJANGO_DEBUG=0 python manage.py runserver` then open the site — you
should get a normal page for the listed host and a 400 for anything else. Note `runserver`
with debug off does not serve static files; that is expected.

---

## Should fix

### 3. The icon tag drops a space and emits empty classes

**Where:** `config/templatetags/icons.py:26-28`

**What's happening:** The tag builds an SVG by replacing the opening string `"<svg "` with
its own attributes:

```python
icon_path = mark_safe(
    svg.replace("<svg ", f"<svg class='{safe_css}' aria-hidden='true'")
)
```

`str.replace` swaps **only the matched text**. The space that was after `<svg ` is gone, so
the attribute it just pasted is glued to the next one. Real output:

```html
<svg class='fill-petrol-text' aria-hidden='true'xmlns="http://www.w3.org/2000/svg" ...>
```

There is no space between `'true'` and `xmlns`. Browsers are forgiving and recover, but the
markup is invalid on every page. The same line also produces `class=''` whenever the tag is
called without a class — which happens in `templates/lists/_empty-list.html:6`.

**Why it matters:** Invalid HTML fails djlint and any HTML validator, and anything less
forgiving than a browser (an HTML-to-PDF step, an email template, a stricter parser) may
drop the `xmlns`. The empty `class=''` is harmless today but is noise in every diff.

**The fix:** Put the space back, and skip the attribute entirely when there is no class:

```python
    safe_css: SafeString = escape(text=css)
    attrs = f"class='{safe_css}' " if css else ""
    icon_path: SafeString = mark_safe(
        svg.replace("<svg ", f"<svg {attrs}aria-hidden='true' ")
    )
```

I ran this version against the real icon files. Output is now:

```html
<svg class='fill-white' aria-hidden='true' xmlns="http://www.w3.org/2000/svg" ...>
<svg aria-hidden='true' xmlns="http://www.w3.org/2000/svg" ...>
```

and `icon("../x")` still raises `ValueError: Bad icon name: ../x`, so the safety check is
untouched.

**How to check:** Render any page and grep the HTML for `true"xmlns`. Zero hits means fixed.

---

### 4. The empty state is one screen tall, inside a page that is already one screen tall

**Where:** `templates/lists/_empty-list.html:1`

**What's happening:**

```django
<div class='grid place-items-center self-center min-h-dvh '>
```

`min-h-dvh` means "at least as tall as the visible screen" (`dvh` = dynamic viewport
height, the phone-friendly version of `vh`). But this block sits inside `main`, inside the
page shell, which is *also* `min-h-dvh` and has a header above it and a footer below it.

**Why it matters:** The page becomes header + one screen + footer, so it always scrolls.
The "Nenhum" message is centred one screen *below* the header, so on a phone the user sees
a header and blank space, and has to scroll to find the message. The footer is pushed
off-screen. Every empty list looks broken — and empty is the normal state until data exists.

**The fix — two edits.** The first version of this document gave only the second one, and it
did not work. The reason is the important lesson:

> `flex-1` is an instruction to a **flex item**. It means nothing unless the element's
> *parent* is a flex container (`display: flex` or `display: grid`).

`<main>` is `flex-1 flex-col` but **not** `flex`, so its display stays `block`, and
`flex-col` is inert too. That is why the empty block never grew. Measured in a browser
before any fix (437px-tall viewport):

```
main        display: block   height: 437
empty box   display: grid    height: 437   flex-basis: auto   <- flex-1 ignored
page        619px tall in a 437px viewport (scrolls)
"Nenhum"    146px below the centre of the content area
```

**Edit 1 — `templates/base.html:42`**, make `main` an actual flex container:

```django
<main class="flex flex-1 flex-col">
```

**Edit 2 — `templates/lists/_empty-list.html:1`**, let the block take the leftover height:

```django
<div class='grid flex-1 place-items-center min-h-0'>
```

Then rebuild the CSS: `make css-build`. `min-h-0` is a new class and the committed
`static/css/app.css` does not contain it, so until you rebuild it does nothing. If you would
rather not touch the CSS, `class='grid flex-1 place-items-center'` alone is enough — the
empty state is small and will never overflow.

**How to check:** measured after the fix, same 437px viewport:

```
main        display: flex    height: 255 (the space left by header + footer)
empty box   display: grid    height: 255   flex-grow: 1
page        437px tall (no scrollbar)
"Nenhum"    exactly on the centre of the content area (0px off), footer visible
```

---

### 5. The `empty_list_icon` block can never be overridden

**Where:** `templates/lists/_empty-list.html:5`

**What's happening:** The empty state declares a block:

```django
{% block empty_list_icon %}
  {% icon 'xmark' '' %}
{% endblock empty_list_icon %}
```

...and `templates/lists/_base.html:13` pulls the file in with `{% include %}`.

This is the important Django rule to learn here:

- `{% extends %}` creates a **parent/child** relationship, and blocks in the child replace
  blocks in the parent. That is how overriding works.
- `{% include %}` renders another template **in isolation**. Its blocks belong to that
  template only. A page that includes it cannot fill those blocks — nothing happens, and
  no error is raised.

I proved it: a child template defining `empty_list_icon` with a different icon still
rendered the X. Silently.

**Why it matters:** The code advertises a customisation point that does not work. Someone
will write that block, see no change, and waste an afternoon. (`templates/orders/_header.html`
works differently — it uses `{% extends %}`, which is why its `date_picker` block *does*
render.)

**The fix:** Pass the icon in as data instead of as a block:

```django
{# templates/lists/_empty-list.html #}
<div class='grid place-items-center flex-1 min-h-0'>
  <div>
    <span class='size-18 grid place-items-center rounded-full p-4 bg-sand-dark fill-sand-line'>
      {% icon empty_list_icon|default:'xmark' '' %}
    </span>
    Nenhum
  </div>
</div>
```

Then any list screen that wants another icon sets `empty_list_icon` in its view context
(`{"empty_list_icon": "receipt"}`). One variable, no template gymnastics.

**How to check:** Pass `empty_list_icon="receipt"` from a view and confirm the receipt
appears.

---

### 6. A non-empty list renders a blank page

**Where:** `templates/lists/_base.html:11-14`

**What's happening:**

```django
{% if items %}
{% else %}
  {% include "lists/_empty-list.html" %}
{% endif %}
```

The "yes, there are items" branch is empty. This is the work named in the last commit
("need to finish list screen"), so it is expected — it is listed so nobody later mistakes
it for a rendering bug.

**Why it matters:** The moment a view passes `items`, the screen shows a header, the date
picker, the footer, and a gap where the rows should be. All the pieces exist except the row
markup.

**The fix:** Fill the true branch when the row template lands, for example:

```django
{% if items %}
  {% for item in items %}
    {% include "lists/_row.html" with item=item %}
  {% endfor %}
{% else %}
  {% include "lists/_empty-list.html" %}
{% endif %}
```

Keep `_row.html` separate: one row template is easier to test and to reuse in the HTMX
partial than a loop inlined in the base.

**How to check:** Pass two dummy items from a preview view; two rows must appear.

---

### 7. The email settings use a key Django does not read

**Where:** `config/settings.py:151-155`

**What's happening:**

```python
MAILERS = {
    "default": {
        "BACKEND": "django.core.mail.backends.console.EmailBackend",
    },
}
```

Django reads `EMAIL_BACKEND`. There is no `MAILERS` setting — I checked the installed
Django (`6.1.3`) directly: `django.conf.global_settings` has `EMAIL_BACKEND` and no
`MAILERS`. So this block is ignored completely.

**Why it matters:** Mail falls back to the default backend, which is SMTP to `localhost:25`.
The first password-reset or order-confirmation email will raise `ConnectionRefusedError`,
and the traceback points at the mail library, not at this setting. You will debug the wrong
thing.

**The fix:** One line replaces five:

```python
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
```

That prints emails to the terminal — exactly what the `MAILERS` block was trying to do.

**How to check:** `python manage.py shell -c 'from django.core.mail import send_mail; send_mail("t","b","a@b.c",["d@e.f"])'`
should print the email instead of raising.

---

### 8. Four copy-pasted header buttons, none with an accessible name

**Where:** `templates/lists/_header.html:17-40`

**What's happening:** Filter, sort, PDF and "new" are the same five-line block four times.
They differ only in the icon name, the fill class of the icon, and the background of the
round "new" button. All four are icon-only, all SVGs are `aria-hidden`, and none of the
buttons has an `aria-label`.

**Why it matters:**

- **Accessibility:** a screen reader announces four buttons with no names — literally
  "button, button, button, button". On TalkBack or VoiceOver the header is unusable.
- **Maintenance:** changing the button shell means editing four places, and the four will
  drift apart.

This is the "merge near-copies that must change together" case: four blocks that must stay
in sync, written four times.

**The fix (minimal):** Add a label and an explicit button type to each:

```django
<button type="button" aria-label="Filtrar" class='...'>
```

`type="button"` matters the day these end up inside a form — otherwise they submit it.

**The fix (tidier):** Drive them from a loop. In the view, or directly in the template with
`{% with %}`:

```django
{% for btn in header_buttons %}
  <button type="button" aria-label='{{ btn.label }}'
          class='size-11 shrink-0 grid place-items-center rounded-full p-1.25'>
    <span class='size-full border grid place-items-center rounded-full p-2
      {% if btn.primary %}bg-petrol-text border-petrol-text{% else %}bg-sand-light border-petrol-text{% endif %}'>
      {% icon btn.icon btn.icon_css %}
    </span>
  </button>
{% endfor %}
```

with context such as:

```python
header_buttons = [
    {"icon": "filter", "label": "Filtrar", "icon_css": "fill-petrol-text"},
    {"icon": "arrow-up-wide-short", "label": "Ordenar", "icon_css": "fill-petrol-text"},
    {"icon": "file-pdf", "label": "Exportar PDF", "icon_css": "fill-petrol-text"},
    {"icon": "plus", "label": "Novo", "icon_css": "fill-white", "primary": True},
]
```

Same markup, one place to change, accessible.

**How to check:** Tab through the header — each button should be announced with its label.
Browser DevTools → Accessibility panel shows the computed name.

---

### 9. There are no tests, and the only real logic is untested

**Where:** `accounts/tests.py`, `customers/tests.py`, `products/tests.py`, `orders/tests.py`,
`tests/`

**What's happening:** `pytest` is configured in `pyproject.toml`, the four `tests.py` files
are the generated placeholder comment, and `pytest --collect-only` reports **zero tests**.

The only function in the project with a branch, a security check and file IO is
`config/templatetags/icons.py:icon()`. It has a path-traversal guard:

```python
if not path.is_relative_to(ICONS):
    raise ValueError(f"Bad icon name: {name}")
```

That guard stops `icon("../../etc/passwd")` from reading files outside `static/icons/`.
Nothing tests it.

**Why it matters:** A tidy-up refactor can delete three lines of that guard and the app
still looks perfect — until something passes an icon name that comes from the database or
the URL. Then it reads and renders a file from anywhere on the server. Guards without tests
are decoration.

**The fix:** Create `tests/test_icons.py`:

```python
import pytest

from config.templatetags.icons import icon


def test_rejects_path_traversal():
    """An icon name may never escape static/icons/."""
    with pytest.raises(ValueError):
        icon("../secret")


def test_escapes_css_class():
    """A quote in the class name must not break out of the attribute."""
    markup = str(icon("xmark", "a'b"))
    assert "&#x27;" in markup


def test_no_empty_class_attribute():
    """No class argument means no class attribute at all."""
    assert "class=''" not in str(icon("xmark"))
```

`pytest-django` is already installed and `DJANGO_SETTINGS_MODULE` is already configured, so
`pytest` picks these up with no extra setup. Note that the third test only passes after
finding 3 is fixed.

**How to check:** `pytest -q` → 3 passed. Then temporarily delete the `is_relative_to` line
and confirm the first test fails. That is how you know a test is worth having.

---

### 10. The type checker is configured to fail and never runs

**Where:** `pyproject.toml:27-29`, `.pre-commit-config.yaml`

**What's happening:** `[tool.mypy]` sets `strict = true`, and the pre-commit config runs only
ruff. Running `mypy .` today reports four errors:

```
config/settings.py:39   Need type annotation for "ALLOWED_HOSTS"
manage.py:8             Function is missing a return type annotation
manage.py:23            Call to untyped function "main" in typed context
config/context_processors.py:4   Function is missing a type annotation
```

**Why it matters:** `mypy` is a type checker: it reads the annotations and proves the code
uses the right types before you run it. If the configured standard is red from commit one,
nobody runs it, and the `strict` setting is a lie. When real errors appear later they are
buried in known noise.

**The fix (verified — I applied it to a scratch copy and mypy reported
"Success: no issues found in 38 source files"):**

`config/settings.py`:

```python
ALLOWED_HOSTS: list[str] = []
```

(if you take the fix from finding 2, annotate the computed list instead:
`ALLOWED_HOSTS: list[str] = [...]`)

`manage.py`:

```python
def main() -> None:
```

`config/context_processors.py`:

```python
from django.conf import settings
from django.http import HttpRequest


def app_name(request: HttpRequest) -> dict[str, str]:
    return {"app_name": settings.APP_NAME}
```

Then add the hook so it stays green:

```yaml
  - repo: https://github.com/pre-commit/mirrors-mypy
    rev: v2.4.1
    hooks:
      - id: mypy
        additional_dependencies: ["django-stubs"]
```

**How to check:** `mypy .` → success, and `pre-commit run --all-files` includes the hook.

---

## Nice to have

### 11. The page title starts with a stray separator

**Where:** `templates/base.html:10`

**What's happening:** `<title>{% block title %}{% endblock %} | AmoraFlow</title>`, and no
template fills the block. Every page renders `<title> | AmoraFlow</title>` — I saw it in the
rendered output.

**Why it matters:** It shows in the browser tab and in bookmarks. Small, but it is the first
thing a user sees.

**The fix:** Give the block a default:

```django
<title>{% block title %}AmoraFlow{% endblock %}</title>
```

or keep the suffix but make it conditional. The simplest version that reads well:

```django
<title>{% block title %}{% endblock %}{% block title_suffix %} | AmoraFlow{% endblock %}</title>
```

and have screens override `title` with their own name.

**How to check:** Tab title reads `AmoraFlow`, not ` | AmoraFlow`.

---

### 12. The back arrow links to the current page

**Where:** `templates/lists/_header.html:3`

**What's happening:** `href="{{ back_url }}"` and `back_url` is never put in the context, so
Django renders `href=""`. An empty href means "the current URL", so clicking "back" reloads
the page you are on. The `aria-label` says "Voltar para a página anterior".

**Why it matters:** The most prominent control in the header does the wrong thing, silently.

**The fix:** A default while the views are still being written:

```django
<a href="{{ back_url|default:'/' }}" ...>
```

**How to check:** Click it from a list screen; you should land on `/`.

---

### 13. The app-name context processor is unused

**Where:** `config/context_processors.py`, `config/settings.py:21,82`

**What's happening:** A module, a setting (`APP_NAME = "AmoraFlow"`) and a registration exist
to inject `{{ app_name }}` into every template. **No template uses `{{ app_name }}`** — I
grepped the whole tree. `templates/base.html` hardcodes "AmoraFlow" instead.

A context processor runs on *every* request, so this one builds a variable nothing reads,
forever.

**Why it matters:** Two names for one thing, and they can disagree. A rename has to touch a
setting and a hardcoded string, and one will be forgotten.

**The fix:** Use it (preferred — one source of truth):

```django
<title>{% block title %}{{ app_name }}{% endblock %}</title>
```

or delete the module and its line in `TEMPLATES` if the name will never change. Do not leave
both.

**How to check:** `grep -rn "app_name" templates/` returns a real use, or the module is gone.

---

### 14. `design/tokens.json` is never read

**Where:** `design/tokens.json`

**What's happening:** A 92-line export of the same 22 colours, the type scale and the font
families that `design/tokens.css` already contains, plus metadata about the Penpot source.
Nothing in the repo reads it: no script, no build step, no config. The `tokens.css` header
even says "Do not hand-edit", so neither file can be treated as the source of truth.

**Why it matters:** Two copies of the palette must be edited together or they drift. The
copy people forget is the one that gets out of date, and then a swatch does not match the
design and nobody knows which value is right.

**The fix:** Keep the useful metadata (source file, page, revision, date, what was excluded)
in the comment block at the top of `design/tokens.css` and delete the JSON — or write the
small script that consumes the JSON to generate the CSS, and let the JSON be the source.
Anything is better than "two files, no rule".

**How to check:** `grep -rn "tokens.json" . --exclude-dir=.git` → either a real consumer or
nothing.

---

### 15. The committed CSS is stale

**Where:** `static/css/app.css`

**What's happening:** The compiled Tailwind output (~12 KB) is committed to git. A fresh
build from the current templates produces **44 fewer rules** than the committed file:
`rounded-2xl`, `h-full`, `flex-row`, `p-1` and others are leftovers from markup that no
longer exists. Nothing needed is missing, so the app works — the file is just not
reproducible from the sources.

**Why it matters:** The file in git slowly fills with rules for screens that were deleted,
and "rebuild the CSS" changes unrelated output, which makes diffs noisy and hides real
changes. It also means a template change can be committed without its CSS, and then
production looks different from local.

**The fix:** Pick one:

1. **Keep committing it**, but rebuild in the same commit as the template change.
   `make css-build` before `git add`.
2. **Stop committing it**: `git rm --cached static/css/app.css`, add
   `static/css/app.css` to `.gitignore`, and run `make css-build` in the deploy step.

Option 2 is cleaner but means the deploy must have the Tailwind binary (the Makefile
downloads it and checks a sha256, so that is already handled).

**How to check:** `make css-build && git diff --stat static/css/app.css` should show no
difference after any template change.

---

### 16. The Python floor is pinned to a patch release

**Where:** `pyproject.toml:3`

**What's happening:** `requires-python = ">=3.13.18"` while `.python-version` says `3.13`.

**Why it matters:** A patch version means "3.13.18 and newer". Anyone on 3.13.0 through
3.13.17 — which is most people — gets refused by `uv sync` for no reason: nothing in this
codebase needs a specific patch release. This is the kind of error that eats an hour on a
second machine.

**The fix:**

```toml
requires-python = ">=3.13"
```

**How to check:** `uv sync` on a machine with a different 3.13 patch level.

---

### 17. Two dependencies are installed for models that do not exist yet

**Where:** `pyproject.toml:6-13`

**What's happening:** `pillow` and `django-phonenumber-field[phonenumbers]` are dependencies,
and `PHONENUMBER_DEFAULT_REGION = "BR"` is in settings. No model has an `ImageField` or a
phone field — `customers`, `products` and `orders` are empty shells.

**Why it matters:** Two packages installed and a settings line that does nothing. `pillow`
is a large binary package, and `phonenumbers` ships a very large metadata table; both slow
down every install and every CI run. It is not broken, just heavier than the code.

**The fix:** Add them back in the commit that introduces the first model that uses them —
the `ImageField` needs `pillow`, the phone field needs `django-phonenumber-field`. If you do,
remember to remove `PHONENUMBER_DEFAULT_REGION` too, or it will sit there as another dead
setting.

**How to check:** `grep -rn "ImageField\|PhoneNumber" --include=*.py .` — if it finds
nothing, the dependencies are not earning their keep.

---

## Suggested order of work

1. **Finding 1** (script tags). Two characters. Unblocks everything HTMX-related.
2. **Finding 2** (debug and hosts). Do it before the first deploy, not after.
3. **Finding 3** and **finding 9** together — fix the icon tag, then lock it down with tests.
4. **Findings 4 and 5** — both are in the empty state, both are small, and together they
   make the list screens usable on a phone.
5. **Finding 8** — the header buttons, with labels, while the header is still being written.
6. **Finding 10** — annotate and wire mypy into pre-commit, so the next nine findings are
   easier to keep out.
7. Everything else at your convenience.

After the fixes, this should all pass:

```bash
python manage.py check
mypy .
pytest -q
pre-commit run --all-files
```

---

## What was not checked

- No dev server was run and no browser click-through was done. Findings 1, 3 and 5 were
  proven by rendering the templates through Django's own template engine, and finding 2 is
  Django's documented behaviour.
- The vendored minified htmx and alpine files, the font binaries, `uv.lock` and the value of
  `.env` were not read. `.env` is not tracked by git, which is correct.
- `customers`, `products` and `orders` have no models or migrations, so there was no data
  model, query or data-loss review to do for them. That review is worth repeating once the
  models land.
- Two smaller observations were deliberately left out: `_svg` is cached for the life of the
  process, so editing an SVG during development needs a server restart (annoying, not
  harmful), and `{% icon 'xmark' '' %}` passes an argument that the fix in finding 3 makes
  unnecessary.

---

## Words used in this document

- **404** — the web server's answer for "there is no file at this path".
- **`dvh`** — dynamic viewport height, a CSS unit equal to the visible height of the screen
  on a phone, accounting for the browser's own bars.
- **Template block** — a named hole in a Django template that a child template can fill.
- **`{% extends %}`** — a template says "I am a child of that one"; child blocks replace
  parent blocks. This is how overriding works.
- **`{% include %}`** — paste another template in, rendered on its own. Blocks inside it
  belong to it alone and cannot be overridden from outside.
- **Context processor** — a function that adds variables to every template render.
- **`mypy --strict`** — a Python type checker in its most demanding mode: every function
  needs annotations and every type must line up.
- **`aria-label`** — the text a screen reader speaks for an element that has no visible text.
- **Path traversal** — an attack where a name like `../../etc/passwd` is used to read files
  outside the intended folder.
