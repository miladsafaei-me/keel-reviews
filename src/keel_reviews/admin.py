"""The moderation queue, as Django admin classes the host registers on its own admin site::

    from keel_reviews.admin import register
    register(admin.site)

Nothing registers itself, so a host that draws its own queue is not handed a second one. A host that mounts the
staff pages of ``panel_urls`` keeps this registration: every page here then sends staff to its twin there, so an old
bookmark or an old notice mail still lands on the right entry.
"""

from __future__ import annotations

import base64

from django.contrib import admin
from django.db.models import Count
from django.shortcuts import redirect
from django.utils.html import format_html, format_html_join
from django.utils.text import Truncator

from . import services
from .models import Entry, EntryImage, OfficialReply, Reviewer
from .panel import panel_url


def _status_action(status: str, label: str):
    def action(modeladmin, request, queryset):
        count = services.moderate(queryset, status)
        modeladmin.message_user(request, f"{count} entr{'ies' if count != 1 else 'y'} marked {label.lower()}.")

    action.short_description = f"Mark as {label.lower()}"
    action.__name__ = f"mark_{status}"
    return action


class ReportedFilter(admin.SimpleListFilter):
    title = "reported"
    parameter_name = "reported"

    def lookups(self, request, model_admin):
        return [("yes", "Reported by readers")]

    def queryset(self, request, queryset):
        return queryset.filter(report_count__gt=0) if self.value() == "yes" else queryset


class OfficialReplyInline(admin.StackedInline):
    model = OfficialReply
    extra = 0
    max_num = len(OfficialReply.KIND_CHOICES)
    fields = ("kind", "name", "body")


class PanelFirst:
    """Send every page of a model to the host's own panel, once ``panel_urls`` is mounted."""

    panel_list, panel_row = "", ""

    def _twin(self, request, object_id=None):
        if object_id is not None and str(object_id).isdigit():
            return panel_url(self.panel_row, int(object_id))
        return panel_url(self.panel_list)

    def changelist_view(self, request, extra_context=None):
        twin = self._twin(request)
        return redirect(twin) if twin else super().changelist_view(request, extra_context)

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        twin = self._twin(request, object_id)
        return redirect(twin) if twin else super().changeform_view(request, object_id, form_url, extra_context)

    def delete_view(self, request, object_id, extra_context=None):
        twin = self._twin(request, object_id)
        return redirect(twin) if twin else super().delete_view(request, object_id, extra_context)

    def history_view(self, request, object_id, extra_context=None):
        twin = self._twin(request, object_id)
        return redirect(twin) if twin else super().history_view(request, object_id, extra_context)


class EntryAdmin(PanelFirst, admin.ModelAdmin):
    panel_list, panel_row = "all", "entry"
    list_display = ("excerpt", "name", "reviewer_email", "verified", "on_page", "profile", "rating", "pictures",
                    "proof", "is_sample", "customer", "helpful", "reports", "status", "created_at")
    list_filter = ("status", ReportedFilter, "profile", "rating", "customer", "is_sample", "deposit", "created_at")
    inlines = [OfficialReplyInline]
    search_fields = ("first_name", "last_name", "reviewer__email", "body")
    list_select_related = ("reviewer", "content_type")
    readonly_fields = ("review", "public_pictures", "proof_pictures", "content_type", "object_id", "profile", "reviewer", "parent", "ip_hash",
                       "proof_verified_at", "customer", "is_sample", "imported_from", "created_at", "updated_at", "approved_at")
    fields = ("status", "first_name", "last_name", "body", "best_part", "weakest_part", *readonly_fields)
    date_hierarchy = "created_at"
    list_per_page = 50
    actions = [
        _status_action(Entry.APPROVED, "Approved"),
        _status_action(Entry.SPAM, "Spam"),
        _status_action(Entry.REJECTED, "Rejected"),
        "verify_proof",
        "unverify_proof",
        "dismiss_reports",
    ]

    @admin.action(description="Proof: mark as verified")
    def verify_proof(self, request, queryset):
        chosen, count = queryset.count(), services.set_proof_verified(queryset, True)
        self.message_user(request, f"Proof verified on {count} of {chosen}. An entry without a proof picture is skipped.")

    @admin.action(description="Proof: remove the verified mark")
    def unverify_proof(self, request, queryset):
        self.message_user(request, f"Mark removed from {services.set_proof_verified(queryset, False)}.")

    @admin.action(description="Dismiss the readers' reports")
    def dismiss_reports(self, request, queryset):
        self.message_user(request, f"{services.dismiss_reports(queryset)} report(s) dismissed.")

    def _twin(self, request, object_id=None):
        if object_id is None and request.GET.get("status__exact") == Entry.PENDING:
            return panel_url("waiting")
        if object_id is None and request.GET.get("reported") == "yes":
            return panel_url("reported")
        return super()._twin(request, object_id)

    def save_model(self, request, obj, form, change):
        if change and "status" in form.changed_data:
            super().save_model(request, obj, form, change)
            services.moderate(Entry.objects.filter(pk=obj.pk), obj.status)
            return
        super().save_model(request, obj, form, change)

    def get_queryset(self, request):
        return super().get_queryset(request).with_votes().annotate(picture_count=Count("images"))

    @admin.display(description="Pictures", ordering="picture_count")
    def pictures(self, obj):
        return obj.picture_count or ""

    @admin.display(description="Proof", boolean=True, ordering="proof_verified_at")
    def proof(self, obj):
        return True if obj.proof_verified_at else None

    @admin.display(description="Helpful", ordering="helpful_count")
    def helpful(self, obj):
        return obj.helpful_count or ""

    @admin.display(description="Reports", ordering="report_count")
    def reports(self, obj):
        return obj.report_count or ""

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


class ReviewerAdmin(PanelFirst, admin.ModelAdmin):
    panel_list, panel_row = "people", "person"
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
