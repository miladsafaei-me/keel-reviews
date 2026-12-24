"""The test site with the staff pages mounted beside the Django admin."""
from django.urls import include, path

from .urls import urlpatterns as base

urlpatterns = [path("staff/reviews/", include("keel_reviews.panel_urls")), *base]
