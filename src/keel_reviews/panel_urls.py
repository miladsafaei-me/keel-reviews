"""The staff pages (panel.py), mounted by the host inside its own panel::

    path("admin-os/reviews/", include("keel_reviews.panel_urls")),
"""

from django.urls import path

from . import panel

app_name = panel.NAMESPACE

urlpatterns = [
    path("", panel.entry_list, name="all"),
    path("waiting/", panel.entry_list, {"view": "waiting"}, name="waiting"),
    path("reported/", panel.entry_list, {"view": "reported"}, name="reported"),
    path("action/", panel.entry_action, name="action"),
    path("<int:pk>/", panel.entry_edit, name="entry"),
    path("<int:pk>/status/", panel.entry_status, name="status"),
    path("people/", panel.people_list, name="people"),
    path("people/<int:pk>/", panel.person_edit, name="person"),
    path("people/<int:pk>/block/", panel.person_block, name="person_block"),
    path("people/<int:pk>/delete/", panel.person_delete, name="person_delete"),
]
