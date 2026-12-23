"""The moderation queue for a host whose admin runs on django-unfold::

    from keel_reviews.admin_unfold import register
    register(admin.site)
"""

from __future__ import annotations

from django.contrib import admin
from unfold.admin import ModelAdmin, StackedInline

from .admin import EntryAdmin, OfficialReplyInline, ReviewerAdmin, register as _register


class UnfoldOfficialReplyInline(OfficialReplyInline, StackedInline):
    pass


class UnfoldEntryAdmin(EntryAdmin, ModelAdmin):
    inlines = [UnfoldOfficialReplyInline]
    date_hierarchy = None  # unfold's own filters cover the dates

    def has_add_permission(self, request):
        return False  # entries come from readers


class UnfoldReviewerAdmin(ReviewerAdmin, ModelAdmin):
    pass


def register(site=admin.site) -> None:
    _register(site, UnfoldEntryAdmin, UnfoldReviewerAdmin)
