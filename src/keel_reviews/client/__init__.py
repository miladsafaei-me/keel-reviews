"""The review section for pages with no server rendering (static landings), cut to one host's prefix and look.

    python -m keel_reviews.client path/to/reviews.json path/to/output/

The configuration is the host's: its prefix, its CSS tokens, its layout choices and its words. The output is two files
the host commits and publishes, ``reviews-widget.js`` (an ES module exporting ``mount``) and ``reviews-widget.css``.
Nothing of this package's name stays in them. Needs only the standard library, so a static site's build can run it.
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
MARK = "rvx"

LOOK = {
    # side: the numbers beside the list. band: a row above it. inline: one line above it.
    "layout": ("side", "band", "inline"),
    # How the reviews sit: ruled rows, bordered boxes, tinted boxes, raised boxes.
    "entry": ("rule", "box", "tint", "raise"),
    "columns": ("1", "2"),
    "avatar": ("circle", "square", "none"),
    # Where the reviewer's line sits: above the words or under them.
    "byline": ("top", "bottom"),
    "bars": ("thin", "thick", "blocks"),
    "form": ("box", "plain", "tint"),
    # Where the home slider's two arrows sit.
    "steps": ("above", "below", "center", "split"),
}

TOKENS = ("ink", "soft", "line", "edge", "surface", "tint", "field", "accent", "on-accent", "star", "danger", "radius", "pill")

TEXTS = {
    "write": "Write a review",
    "empty": "No reviews yet. Yours can be the first.",
    "form_title": "Your review",
    "send": "Send review",
    "overall": "Overall rating",
    "body": "What should other traders know?",
    "details": "Add details",
    "best": "Best part",
    "weakest": "Weakest part",
    "brokers": "Brokers you use it with",
    "other_broker": "Another broker",
    "pictures": "Screenshots",
    "captcha": "Quick check: what is the answer?",
    "helpful": "Helpful",
    "report": "Report",
    "reply": "Reply",
    "more": "Show more reviews",
    "verified": "Email verified",
    "best_shown": "Best",
    "weakest_shown": "Weakest",
    "uses_with": "Uses it with",
    "sort": "Sort reviews",
    "count": "{count} reviews",
    "count_one": "1 review",
    "slider": "Reviews from every page",
    "previous": "Previous reviews",
    "next": "More reviews",
    "read_on": "Read it on {page}",
    "samples": "Sample reviews for checking the design. Only signed-in staff see them.",
    "line": "{average} of 5 from {count} trader reviews",
    "line_one": "{average} of 5 from 1 trader review",
}


def star_path(inner: float, size: int = 20) -> str:
    """A five-point star; ``inner`` (0.38 sharp to 0.6 full) is the host's own cut of it."""
    middle, outer = size / 2, size / 2 - 0.6
    points = []
    for step in range(10):
        reach = outer if step % 2 == 0 else outer * inner
        angle = math.pi * step / 5 - math.pi / 2
        points.append(f"{middle + reach * math.cos(angle):.2f} {middle + 0.5 + reach * math.sin(angle):.2f}")
    return "M" + "L".join(points) + "Z"


def _choose(css: str, look: dict) -> str:
    """Keep the ``/*[key=value|value]*/ ... /*[end]*/`` blocks this host's look asks for."""
    def keep(match):
        key, values = match.group(1), match.group(2).split("|")
        return match.group(3) if look[key] in values else ""
    return re.sub(r"/\*\[(\w+)=([\w|]+)\]\*/(.*?)/\*\[end\]\*/", keep, css, flags=re.S)


def build(config: dict) -> tuple[str, str]:
    """(script, stylesheet) for one host's configuration."""
    prefix = config["prefix"]
    if not re.fullmatch(r"[a-z][a-z0-9]+", prefix):
        raise ValueError(f"prefix {prefix!r} must be lower-case letters and digits")
    look = {key: str(config.get("look", {}).get(key, values[0])) for key, values in LOOK.items()}
    for key, value in look.items():
        if value not in LOOK[key]:
            raise ValueError(f"look.{key} is {value!r}, not one of {LOOK[key]}")
    missing = [key for key in TOKENS if key not in config["tokens"]]
    unknown = sorted(set(config.get("texts", {})) - set(TEXTS))
    if missing or unknown:
        raise ValueError(f"tokens missing: {missing}; unknown texts: {unknown}")

    settings = {
        "star": star_path(float(config.get("star", 0.48))),
        "avatar": look["avatar"] != "none",
        "bylineBottom": look["byline"] == "bottom",
        "texts": {**TEXTS, **config.get("texts", {})},
    }
    script = (HERE / "widget.js").read_text().replace('"__SETTINGS__"', json.dumps(settings, ensure_ascii=False))
    css = _choose((HERE / "widget.css").read_text(), look)
    css = css.replace("/*__TOKENS__*/", "\n  ".join(f"--{MARK}-{key}: {config['tokens'][key]};" for key in TOKENS))
    css += config.get("css", "")
    return tuple(re.sub(rf"\b{MARK}(?=[-A-Z])", prefix, text) for text in (script, css))


def write(config_path: Path, out: Path) -> None:
    script, css = build(json.loads(Path(config_path).read_text()))
    out.mkdir(parents=True, exist_ok=True)
    (out / "reviews-widget.js").write_text(script)
    (out / "reviews-widget.css").write_text(css)
