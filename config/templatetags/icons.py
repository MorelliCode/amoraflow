from functools import cache
from pathlib import Path

from django import template
from django.conf import settings
from django.utils.html import escape
from django.utils.safestring import SafeString, mark_safe

register = template.Library()

ICONS: Path = (Path(settings.BASE_DIR) / "static" / "icons").resolve()


@cache
def _svg(name: str) -> str:
    path: Path = (ICONS / f"{name}.svg").resolve()
    if not path.is_relative_to(ICONS):
        raise ValueError(f"Bad icon name: {name}")
    return path.read_text(encoding="utf-8")


@register.simple_tag
def icon(name: str, css: str = "") -> SafeString:
    svg: str = _svg(name)
    safe_css: SafeString = escape(text=css)
    attrs: str = f"class='{safe_css}' " if css else ""

    icon_path: SafeString = mark_safe(
        svg.replace("<svg ", f"<svg {attrs}aria-hidden='true' ")
    )

    return icon_path
