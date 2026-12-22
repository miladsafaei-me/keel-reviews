"""The moderation queue, as Django admin classes the host registers on its own admin site::

    from keel_reviews.admin import register
    register(admin.site)

Nothing registers itself, so a host that draws its own queue is not handed a second one.
"""

from __future__ import annotations

import base64

from django.contrib import admin
from django.db.models import Count
from django.utils.html import format_html, format_html_join
from django.utils.text import Truncator

from . import services
from .models import Entry, EntryImage, Reviewer


def _status_action(status: str, label: str):
    def action(modeladmin, request, queryset):
        count = services.moderate(queryset, status)
        modeladmin.message_user(request, f"{count} entr{'ies' if count != 1 else 'y'} marked {label.lower()}.")

    action.short_description = f"Mark as {label.lower()}"
    action.__name__ = f"mark_{status}"
    return action


class EntryAdmin(admin.ModelAdmin):
    list_display = ("excerpt", "name", "reviewer_email", "verified", "on_page", "profile", "rating", "pictures",
                    "status", "created_at")
    list_filter = ("status", "profile", "rating", "deposit", "created_at")
    search_fields = ("first_name", "last_name", "reviewer__email", "body")
    list_select_related = ("reviewer", "content_type")
    readonly_fields = ("review", "public_pictures", "proof_pictures", "content_type", "object_id", "profile", "reviewer", "parent", "ip_hash",
                       "created_at", "updated_at", "approved_at")
    fields = ("status", "first_name", "last_name", "body", "best_part", "weakest_part", *readonly_fields)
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

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(picture_count=Count("images"))

    @admin.display(description="Pictures", ordering="picture_count")
    def pictures(self, obj):
        return obj.picture_count or ""

    @admin.display(description="Review")
    def review(self, obj):
        """Stars, criteria, answers, brokers and deposit, as the author gave them."""
        rows = [("Stars", f"{obj.rating} of 5")] if obj.rating else []
        rows += [(row["label"], f"{row['score']} of 5") for row in obj.criteria]
        rows += [(row["label"], row["value"]) for row in obj.facts]
        if obj.trades_with:
            rows.append(("Trades with", ", ".join(obj.trades_with)))
        if obj.deposit_label:
            rows.append(("Deposited", obj.deposit_label))
        return format_html_join("", "<div>{}: <strong>{}</strong></div>", rows) if rows else "-"

    def _pictures(self, obj, kind):
        """The stored pictures drawn into the page itself: an unapproved picture or a proof has no address."""
        rows = [(base64.b64encode(bytes(image.data)).decode(), image.width, image.height)
                for image in obj.images.all() if image.kind == kind]
        return format_html_join(
            "", '<img src="data:image/webp;base64,{}" width="{}" height="{}" alt="" '
                'style="display:block;max-width:min(100%,480px);height:auto;margin-bottom:12px">', rows) if rows else "-"

    @admin.display(description="Public pictures (shown once approved)")
    def public_pictures(self, obj):
        return self._pictures(obj, EntryImage.PUBLIC)

    @admin.display(description="Proof (staff only, never shown)")
    def proof_pictures(self, obj):
        return self._pictures(obj, EntryImage.PROOF)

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
