from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.shortcuts import get_object_or_404, render
from django.urls import include, path

from tests.models import Article
import tests.urls  # noqa: F401 - registers the moderation queue


def page(request, profile="broker"):
    return render(request, "demo/page.html", {
        "item": get_object_or_404(Article, pk=1), "profile": profile,
        "profiles": ["story", "broker", "prop_firm", "product"],
    })


urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("keel_reviews.urls")),
    path("", page),
    path("demo/<slug:profile>", page, name="demo"),
    *static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT),
]
