from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.urls import include, path

from keel_reviews import client
from tests.models import Article
import tests.urls  # noqa: F401 - registers the moderation queue


def page(request, profile="broker"):
    return render(request, "demo/page.html", {
        "item": get_object_or_404(Article, pk=1), "profile": profile,
        "profiles": ["story", "broker", "prop_firm", "product"],
    })


LOOKS = [
    {"layout": "side", "entry": "rule", "bars": "thin", "form": "box"},
    {"layout": "band", "entry": "box", "columns": "2", "avatar": "square", "bars": "thick", "form": "tint"},
    {"layout": "inline", "entry": "raise", "avatar": "none", "byline": "bottom", "bars": "blocks", "form": "plain"},
]
TOKENS = {
    "ink": "light-dark(#16181d, #eceef2)", "soft": "light-dark(#565c69, #a4abb8)", "line": "light-dark(#dfe2e8, #343943)",
    "edge": "light-dark(#7c8391, #7c8391)", "surface": "light-dark(#fff, #1b1e24)", "tint": "light-dark(#f3f4f7, #22262d)",
    "field": "light-dark(#fff, #14161a)", "accent": "light-dark(#1f4fd1, #9bb6ff)", "on-accent": "light-dark(#fff, #0d1226)",
    "star": "light-dark(#b86e00, #f0b23c)", "danger": "light-dark(#b3261e, #ff9c93)", "radius": "0.75rem", "pill": "0.5rem",
}


def landing(request, look=0, part="page"):
    """A static landing page that knows only the widget's two files, once per layout."""
    script, css = client.build({"prefix": "acme", "tokens": TOKENS, "look": LOOKS[look]})
    if part != "page":
        return HttpResponse(script if part == "js" else css, content_type="text/javascript" if part == "js" else "text/css")
    return render(request, "demo/landing.html", {"look": look})


urlpatterns = [
    path("tool", landing),
    path("tool/<int:look>", landing, name="landing"),
    path("tool/<int:look>.<slug:part>", landing, name="landing_file"),
    path("admin/", admin.site.urls),
    path("", include("keel_reviews.urls")),
    path("", page),
    path("demo/<slug:profile>", page, name="demo"),
    *static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT),
]
