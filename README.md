# AmoraFlow

AmoraFlow is a mobile-first back office for a small business. It keeps customers, products
and the orders between them, and it is built as a server-rendered Django app with htmx for
the small interactions.

The interface is in Brazilian Portuguese and sized for a phone: a 28rem-wide shell with a
header, a content area and a footer.

The project is early work in progress. The skeleton, the design system, the shared
list-screen layout and three read-only list screens exist. There are no models for customers,
products or orders yet, so the app stores none of them.

## What the app is for

The target user is a one-person or family business that needs to look up a customer, check a
product price, or find an order quickly. That rules out an ERP and rules out a single-page
app.

So pages are rendered on the server. Django templates produce the HTML, and htmx handles the
few places where part of a page has to change: filtering a list, changing a date range,
updating a row. There is no JavaScript build step.

Every screen has to fit a phone viewport without horizontal scrolling, and without vertical
scrolling when the content already fits. The current list screen is the reference for that
layout.

Colours, type sizes and the container width come from a Penpot file, exported into
`design/tokens.css`. Templates use the Tailwind utilities generated from those tokens, so
there are no raw hex values in the markup. Changing the palette means changing it in Penpot
and re-extracting.

The rest of the project is deliberately small: four Django apps, one database, no background
workers and no cache layer.

### What exists

- A Django project skeleton in `config/` with a custom user model, `accounts.User`.
- Design tokens, two vendored fonts and a compiled Tailwind stylesheet.
- A shared list-screen layout with a header, an optional date range filter and an empty state.
- Read-only list screens for customers, products and orders at `/clientes/`, `/produtos/` and
  `/pedidos/`.
- An icon template tag that inlines SVG files from `static/icons/`. It is registered as a
  template builtin, so templates never need `{% load %}`.
- Preview routes for the shell and for the shared list layout.

### What is missing

- Models for customers, products and orders. Those apps are empty placeholders.
- Detail, create and edit screens. The list screens can only show the empty state.
- Filtering, ordering and the list header buttons. They are drawn but do nothing yet.
- htmx attributes and Alpine directives. Both libraries load in the shell, but no template
  uses either one yet.
- Forms, apart from the admin.
- Login and account screens. Only the Django admin has a login.
- A home page. `/` has no route, so the site root is a 404.

## Stack

| Layer | Choice | Notes |
| --- | --- | --- |
| Language | Python 3.13 | `.python-version`; the virtualenv runs 3.13.18 |
| Framework | Django 6.1.3 | Templates and admin |
| Packages | uv | `uv.lock` is committed, `.venv` is not |
| Database | PostgreSQL 17 | Local instance from `docker-compose.yaml`, `127.0.0.1:5432` |
| CSS | Tailwind CSS 4.3.5 | Standalone binary, no Node.js, driven by the `Makefile` |
| Interactivity | htmx 2.0.11, Alpine.js 3.17.5 | Vendored in `static/vendor/`; loaded by every page, used by no template yet |
| Icons | Font Awesome Free 7.3.1 | SVGs vendored in `static/icons/` |
| Fonts | Jost, Waterfall | Vendored in `static/fonts/`, both SIL OFL 1.1 |
| App server | gunicorn 27.0.1 | Not wired into a process manager yet |
| Django extras | django-htmx 1.29, django-phonenumber-field 9.0, Pillow 13, python-dotenv 1.2 | htmx middleware installed; phone numbers default to BR |
| Dev extras | django-debug-toolbar 8.0, django-browser-reload 1.21 | Installed but not enabled in `settings.py` |
| Tooling | ruff 0.17, mypy 2.4, pytest 9, pytest-cov 7, djlint | Configured in `pyproject.toml` and `.pre-commit-config.yaml`; djlint has no target |

## Project layout

```
accounts/            Custom user model, admin registration and its migration
customers/           List view, URL, templates; no models
products/            List view, URL, templates; no models
orders/              List view, URL, templates; no models
config/
  settings.py        Settings; reads SECRET_KEY from .env
  urls.py            Admin, the app includes and the DEBUG-only preview routes
  context_processors.py  Exposes APP_NAME to templates as app_name
  templatetags/
    icons.py         {% icon 'name' 'css-classes' %}, a template builtin
assets/input.css     Tailwind entry point, imports the tokens, scans templates/
bin/tailwindcss      Downloaded by make, git-ignored
design/tokens.css    Generated design tokens and @font-face rules
design/tokens.json   Export record from Penpot, not read by anything
static/
  css/app.css        Compiled Tailwind output, committed
  fonts/ icons/ vendor/
templates/
  base.html          Page shell: head, scripts, shell div, header/content/overlays blocks
  footer.html
  lists/             Shared list layout, header and empty state
  orders/            Orders list screen, its own header and the date picker
tests/               Pytest tests for the icon tag, screens, shell and URL names
Makefile             CSS targets, downloads the Tailwind binary
```

## Getting started

You need Python 3.13, uv, Docker with Compose, make and curl. uv will fetch Python 3.13 if
the machine does not have it, so only uv itself has to be installed up front:
`curl -LsSf https://astral.sh/uv/install.sh | sh`.

Install the Python dependencies. This creates `.venv/` from `uv.lock` and installs the dev
group:

```bash
uv sync
```

Create your environment file. `.env` is git-ignored and must not be committed:

```bash
cp .env.example .env
```

It needs a Django secret key, which `python-dotenv` loads from `.env`. Generate one with the
project interpreter and replace `CHANGE_ME` with it:

```bash
uv run python -c "import secrets; print(secrets.token_urlsafe(50))"
```

Settings read the key with `os.environ["SECRET_KEY"]`, so a missing `.env` stops the app at
import time with a `KeyError`.

Start the database:

```bash
docker compose up -d db
```

The container runs `postgres:17` with database `amoraflow`, user `amoraflow` and password
`devonly` unless `POSTGRES_PASSWORD` is set. It publishes on `127.0.0.1:5432` only.

Create the schema and an admin user:

```bash
uv run manage.py migrate
uv run manage.py createsuperuser
```

Only `accounts` has migrations. The other apps get tables when their models exist, created
with `uv run manage.py makemigrations customers products orders`.

Run the stylesheet watcher in one terminal and the server in another:

```bash
make css
```

```bash
uv run manage.py runserver
```

Open <http://127.0.0.1:8000/pedidos/>, <http://127.0.0.1:8000/produtos/> or
<http://127.0.0.1:8000/clientes/> for the list screens. <http://127.0.0.1:8000/admin/> creates
users, and <http://127.0.0.1:8000/preview-list/> renders the shared list layout with an empty
context.

The dev server opens a database connection during its startup check. If the container is not
running, `runserver` exits with `psycopg.OperationalError: connection failed: connection to
server at "127.0.0.1", port 5432 failed: Connection refused` instead of starting. Start the
database first.

## Commands

| Task | Command |
| --- | --- |
| Django management | `uv run manage.py <command>` |
| Rebuild CSS once | `make css-build` |
| Watch templates and rebuild CSS | `make css` |
| Dev server | `uv run manage.py runserver` |
| Tests | `uv run pytest` |
| Lint | `uv run ruff check .` |
| Format | `uv run ruff format .` |
| Type check | `uv run mypy .` |
| All commit hooks | `uv run pre-commit run --all-files` |
| Static files for deploy | `uv run manage.py collectstatic` |

A bare `make` downloads the Tailwind binary into `bin/` and verifies its SHA-256.

## UI conventions

Design tokens live in `design/tokens.css` as Tailwind `@theme` variables such as
`--color-sand`, `--text-page` and `--container-app`. The header of that file says it is
generated from the Penpot design, so edit the design and re-extract rather than changing
values in place. Templates then use the utilities that follow from the tokens:
`bg-sand-light`, `text-page`, `max-w-app`.

Tailwind scans templates only. `assets/input.css` declares
`@source "../templates/**/*.html"`, which means a class name that appears only in Python or
in a hand-written script will not be generated. Write utility classes as literal text in
templates, and run `make css-build` after adding a new one, otherwise the class does nothing.
`static/css/app.css` is committed, so a template change and its rebuilt CSS belong in the
same commit.

Icons are inlined with `{% icon 'receipt' 'fill-wine' %}`. `config.templatetags.icons` sits in
`TEMPLATES["OPTIONS"]["builtins"]`, so no `{% load %}` is needed. The tag reads
`static/icons/receipt.svg`, adds `aria-hidden='true'` and drops the file contents into the
page, so the icon takes its fill from the classes you pass. Icon names are file names without
the extension. A name that tries to leave `static/icons/` raises a `ValueError`. Because the
SVG is hidden from assistive technology, a button containing only an icon needs its own
`aria-label`.

The page shell in `templates/base.html` is a `min-h-dvh` flex column holding a header block,
`<main class="flex flex-1 flex-col">`, the footer and an `overlays` block. The title is
`{{ page_title }} | {{ app_name }}`, and `app_name` comes from the context processor. `main` is
a real flex container, so a child that should take the leftover height uses `flex-1`.

List screens extend `templates/lists/_base.html`, which provides the header and the empty
state, and fill `{% block header %}` and `{% block content %}`. The orders screen swaps in
`templates/orders/_header.html`, which extends `lists/_header.html` and fills its `date_picker`
block with `orders/_date-picker.html`. A `{% block %}` inside a template that was pulled in
with `{% include %}` cannot be overridden from the outside; use `{% extends %}` or the context
instead, which is why the empty state arrives as `empty_state` in the view context.

Interface copy is Brazilian Portuguese (`LANGUAGE_CODE = "pt-br"`,
`TIME_ZONE = "America/Bahia"`). Code, comments and documentation are English.

## Preview routes

`config/urls.py` adds these routes only while `DEBUG` is true, so they never reach
production:

| URL | Template |
| --- | --- |
| `/preview-base/` | `base.html`, the bare shell |
| `/preview-list/` | `lists/_base.html`, header and empty state |

They render with an empty context: `/preview-base/` is the bare shell, and `/preview-list/` adds
the header and the empty-state layout, with blank copy because `empty_state` is not in the
context. They exist so a template can be reviewed on its own, without a view behind it.

While `DEBUG` is true, `base.html` also carries an outline overlay for checking the layout
by eye: press Ctrl+D (Cmd+D on macOS, which the listener also accepts) to toggle a coloured
outline on every element, one colour per nesting level.

## Checks

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest
uv run mypy .
uv run pre-commit run --all-files
```

All of them pass. ruff, ruff-format and mypy run on every commit through pre-commit. mypy is
`strict` with django-stubs and covers the whole project, views and tests included. pytest
collects eleven tests: four for the icon tag (traversal, absolute path, escaping, the absent
class attribute), one parametrized over the three list screens, one for the shell assets and
one parametrized over the three URL names. djlint is installed but not called by any target.

## Known issues

`DEBUG = True` and `ALLOWED_HOSTS = []` are hardcoded in `config/settings.py`. Deployed as it
is, the app serves tracebacks and settings to anyone who triggers an error. With `DEBUG`
switched off and the host list still empty, every request returns 400.

The four buttons in the list header — filter, order, download and new record — carry
`aria-label`s but no behaviour. Filtering and ordering are htmx work that has not been
written.

## Deployment

Nothing is automated yet. The intended shape is gunicorn serving
`config.wsgi:application` behind a reverse proxy that also serves `staticfiles/` and
`media/`, with `uv run manage.py collectstatic --noinput` and `make css-build` run during the
release. The database is PostgreSQL 17, matching the major version in production, and
`ALLOWED_HOSTS` holds the real hostname. Do not deploy before the two settings in the
previous section are fixed.

## Repository

<git@github.com:MorelliCode/amoraflow.git>

## License

There is no licence file yet, so treat the code as all rights reserved until one is added.
