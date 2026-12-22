from django.contrib import admin
from django.urls import include, path

from keel_reviews.admin import register
from keel_reviews.models import Entry

if not admin.site.is_registered(Entry):
    register(admin.site)

urlpatterns = [path("admin/", admin.site.urls), path("", include("keel_reviews.urls"))]
