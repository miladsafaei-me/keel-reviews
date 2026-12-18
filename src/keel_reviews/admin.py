"""The moderation queue, as Django admin classes the host registers on its own admin site::

    from keel_reviews.admin import register
    register(admin.site)

Nothing registers itself, so a host that draws its own queue is not handed a second one.
"""

from __future__ import annotations

from django.contrib import admin
from django.utils.html import format_html
from django.utils.text import Truncator

from . import services
from .models import Entry, Reviewer


def _status_action(status: str, label: str):
    def action(modeladmin, request, queryset):
        count = services.moderate(queryset, status)
        modeladmin.message_user(request, f"{count} entr{'ies' if count != 1 else 'y'} marked {label.lower()}.")

    action.short_description = f"Mark as {label.lower()}"
    action.__name__ = f"mark_{status}"
    return action


class EntryAdmin(admin.ModelAdmin):
    list_display = ("excerpt", "name", "reviewer_email", "verified", "on_page", "profile", "status", "created_at")
    list_filter = ("status", "profile", "created_at")
    search_fields = ("first_name", "last_name", "reviewer__email", "body")
    list_select_related = ("reviewer", "content_type")
    readonly_fields = ("content_type", "object_id", "profile", "reviewer", "parent", "ip_hash",
                       "created_at", "updated_at", "approved_at")
    fields = ("status", "first_name", "last_name", "body", *readonly_fields)
    date_hierarchy = "created_at"
    list_per_page = 50
    actions = [
        _status_action(Entry.APPROVED, "Approved"),
        _status_action(Entry.SPAM, "Spam"),
        _status_action(Entry.REJECTED, "Rejected"),
    ]

    def save_model(self, request, obj, form, change):
        if change and "status" in form.changed_data:
            super().save_model(request, obj, form, change)
            services.moderate(Entry.objects.filter(pk=obj.pk), obj.status)
            return
        super().save_model(request, obj, form, change)

    @admin.display(description="Entry")
    def excerpt(self, obj):
        prefix = "Reply: " if obj.parent_id else ""
        return prefix + Truncator(obj.body).chars(80)

    @admin.display(description="Name", ordering="first_name")
    def name(self, obj):
        return f"{obj.first_name} {obj.last_name}"

    @admin.display(description="Email", ordering="reviewer__email")
    def reviewer_email(self, obj):
        return obj.reviewer.email

    @admin.display(description="Verified", boolean=True)
    def verified(self, obj):
        return obj.reviewer.is_verified

    @admin.display(description="Page")
    def on_page(self, obj):
        target = obj.target
        if target is None:
            return "(gone)"
        title = Truncator(str(target)).chars(60)
        url = getattr(target, "get_absolute_url", None)
        return format_html('<a href="{}" target="_blank" rel="noopener">{}</a>', url(), title) if url else title


class ReviewerAdmin(admin.ModelAdmin):
    list_display = ("email", "first_name", "last_name", "email_verified_at", "approved_count", "trusted",
                    "blocked", "created_at")
    list_filter = ("blocked", "email_verified_at")
    search_fields = ("email", "first_name", "last_name")
    readonly_fields = ("email", "user", "email_verified_at", "verify_sent_at", "approved_count",
                       "created_at", "updated_at")
    fields = ("first_name", "last_name", "blocked", *readonly_fields)
    list_per_page = 50
    actions = ["block", "unblock"]

    @admin.display(description="Trusted", boolean=True)
    def trusted(self, obj):
        return obj.is_trusted

    @admin.action(description="Block (new entries go to spam)")
    def block(self, request, queryset):
        self.message_user(request, f"{queryset.update(blocked=True)} blocked.")

    @admin.action(description="Unblock")
    def unblock(self, request, queryset):
        self.message_user(request, f"{queryset.update(blocked=False)} unblocked.")


def register(site=admin.site, entry_admin=EntryAdmin, reviewer_admin=ReviewerAdmin) -> None:
    site.register(Entry, entry_admin)
    site.register(Reviewer, reviewer_admin)
