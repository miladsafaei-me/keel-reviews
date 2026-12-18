"""The package's public addresses. The host includes them at its root::

    path("", include("keel_reviews.urls")),

/api/reviews/submit          POST, one entry
/api/reviews/list            GET, one page of approved entries (and a fresh anti-spam bundle with form=1)
/reviews/verify/<token>      the email verification landing, noindex
"""

from django.urls import path

from . import views

app_name = "keel_reviews"

urlpatterns = [
    path("api/reviews/submit", views.submit, name="submit"),
    path("api/reviews/list", views.entries, name="list"),
    path("reviews/verify/<str:token>", views.verify, name="verify"),
]
