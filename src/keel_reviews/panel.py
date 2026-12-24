"""The staff pages of comments and reviews, inside the host's own panel: every entry, the waiting and the reported
ones, the page one entry is edited on, and the people who wrote them.

    path("admin-os/reviews/", include("keel_reviews.panel_urls")),

``KEEL_REVIEWS["panel"]`` names the shell they are drawn in and the host's words (``conf.PANEL_DEFAULTS``). Once they
are mounted, the Django admin's own pages for the same rows send staff here (``admin.PanelFirst``), and the notice
mail links here. Who may enter is what the Django admin asks: the change permission of the model.
"""

from __future__ import annotations

import base64
from functools import wraps
from urllib.parse import urlencode

from django import forms
from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import NoReverseMatch, reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.module_loading import import_string
from django.utils.text import capfirst
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from . import services
from .conf import panel_setting, setting
from .models import Entry, EntryImage, EntryVote, OfficialReply, Reviewer

PAGE_SIZE = 25
NAMESPACE = "keel_reviews_panel"
# The actions of the bulk bar and of the edit page's side column, beside the four statuses.
ACTIONS = [("dismiss_reports", "Dismiss the reports"), ("verify_proof", "Mark the proof as verified"),
           ("unverify_proof", "Remove the verified mark")]


def panel_url(name: str, *args) -> str:
    """The address of one of these pages, or "" when the host has not mounted them."""
    try:
        return reverse(f"{NAMESPACE}:{name}", args=args)
    except NoReverseMatch:
        return ""


def nav_items(icons: dict | None = None) -> list[dict]:
    """The sidebar entries of these pages, in the shape both panel shells read. ``icons`` renames the default ones."""
    words, icons = panel_setting("words"), {"all": "message-circle", "waiting": "message-circle",
                                            "reported": "alert-triangle", "people": "users", **(icons or {})}
    rows = [("all", f"All {words['entries']}"), ("waiting", f"Waiting {words['entries']}"),
            ("reported", f"Reported {words['entries']}"), ("people", capfirst(words["people"]))]
    return [{"label": label, "icon": icons[name], "url": panel_url(name), "match_prefix": panel_url(name)}
            for name, label in rows]


def staff_page(permission: str):
    """Open to signed-in staff who hold ``permission``. The page is never cached and never indexed."""
    def decorate(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            user = request.user
            if not user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if not (user.is_active and user.is_staff and user.has_perm(permission)):
                raise PermissionDenied
            response = view(request, *args, **kwargs)
            response["X-Robots-Tag"] = "noindex, nofollow"
            return response

        return never_cache(wrapped)

    return decorate


entry_page = staff_page("keel_reviews.change_entry")
people_page = staff_page("keel_reviews.change_reviewer")


def _render(request, template: str, context: dict):
    return import_string(panel_setting("render"))(request, template, {
        "panel_base": panel_setting("base_template"), "words": panel_setting("words"),
        "page_pretitle": capfirst(panel_setting("words")["entries"]), **context})


def _back(request, fallback: str):
    """Where the form says it came from, when that is a page of this site."""
    target = request.POST.get("next", "")
    if url_has_allowed_host_and_scheme(target, {request.get_host()}, require_https=request.is_secure()):
        return redirect(target)
    return redirect(fallback)


def _counts() -> dict:
    counts = Entry.objects.aggregate(
        all=Count("pk"), samples=Count("pk", filter=Q(is_sample=True)),
        **{status: Count("pk", filter=Q(status=status)) for status, _label in Entry.STATUS_CHOICES})
    counts["reported"] = EntryVote.objects.filter(kind=EntryVote.REPORT).values("entry").distinct().count()
    return counts


def _rows(queryset):
    """The entries with everything a row shows, at the same number of queries whatever the page holds."""
    return queryset.with_votes().select_related("reviewer", "parent").prefetch_related("target").annotate(
        picture_count=Count("images", filter=Q(images__kind=EntryImage.PUBLIC)),
        proof_count=Count("images", filter=Q(images__kind=EntryImage.PROOF)))


def _dress(entries) -> list:
    """Give each entry its page's title and address, and say when that page is gone."""
    entries = list(entries)
    for entry in entries:
        target = entry.target
        address = getattr(target, "get_absolute_url", None)
        entry.page_title = str(target) if target is not None else ""
        entry.page_url = address() if address else ""
    return entries


VIEWS = {
    "all": ("All {entries}", "Every one that was ever sent, whatever its status."),
    "waiting": ("Waiting {entries}", "Not on the site yet. Approve one here, or open it to edit it first."),
    "reported": ("Reported {entries}", "Readers asked you to look at these."),
}


@entry_page
def entry_list(request, view="all"):
    rows, asked = Entry.objects.all(), {}
    if view == "waiting":
        rows = rows.filter(status=Entry.PENDING)
    elif view == "reported":
        rows = rows.filter(pk__in=EntryVote.objects.filter(kind=EntryVote.REPORT).values("entry"))
    elif request.GET.get("status") in dict(Entry.STATUS_CHOICES):
        asked["status"] = request.GET["status"]
        rows = rows.filter(status=asked["status"])
    search = request.GET.get("q", "").strip()
    if search:
        asked["q"] = search
        for word in search.split():
            rows = rows.filter(Q(first_name__icontains=word) | Q(last_name__icontains=word)
                               | Q(reviewer__email__icontains=word) | Q(body__icontains=word))
    if request.GET.get("stars") in {"1", "2", "3", "4", "5"}:
        asked["stars"] = request.GET["stars"]
        rows = rows.filter(rating=int(asked["stars"]))
    if request.GET.get("made") in {"readers", "samples"}:
        asked["made"] = request.GET["made"]
        rows = rows.filter(is_sample=asked["made"] == "samples")
    if request.GET.get("order") == "oldest":
        asked["order"] = "oldest"
    counts, words = _counts(), panel_setting("words")
    # Counted before the rows are dressed: the count needs none of their joins.
    page_obj = Paginator(rows.order_by("created_at" if "order" in asked else "-created_at", "pk"),
                         PAGE_SIZE).get_page(request.GET.get("page"))
    order = {row: place for place, row in enumerate(page_obj.object_list.values_list("pk", flat=True))}
    entries = sorted(_dress(_rows(Entry.objects.filter(pk__in=order))), key=lambda entry: order[entry.pk])
    title, subtitle = VIEWS[view]
    everything = panel_url("all")
    tabs = [{"label": "All", "url": everything, "count": counts["all"], "key": "all",
             "current": view == "all" and "status" not in asked},
            {"label": "Waiting", "url": panel_url("waiting"), "count": counts[Entry.PENDING], "key": Entry.PENDING,
             "current": view == "waiting" or asked.get("status") == Entry.PENDING}]
    tabs += [{"label": label, "url": f"{everything}?status={status}", "count": counts[status], "key": status,
              "current": asked.get("status") == status}
             for status, label in Entry.STATUS_CHOICES if status != Entry.PENDING]
    tabs.append({"label": "Reported", "url": panel_url("reported"), "count": counts["reported"], "key": "reported",
                 "current": view == "reported"})
    filters = {key: value for key, value in asked.items() if key != "status"}
    return _render(request, "keel_reviews/panel/list.html", {
        "page_title": title.format(**words), "page_subtitle": subtitle, "entries": entries, "page_obj": page_obj,
        "tabs": tabs, "asked": asked, "filtered": bool(filters), "query": urlencode(asked), "counts": counts,
        "rated": any(profile.get("rating") for profile in setting("profiles").values()), "stars": [5, 4, 3, 2, 1],
        "statuses": Entry.STATUS_CHOICES, "actions": ACTIONS, "here": request.get_full_path(),
        "clear_url": f"{request.path}?status={asked['status']}" if "status" in asked else request.path,
        "may_delete": request.user.has_perm("keel_reviews.delete_entry"),
    })


@entry_page
@require_POST
def entry_status(request, pk):
    """One entry's status, from a row's button. The script asks for JSON and redraws the row in place; without the
    script the same form comes back to the list."""
    entry, status = get_object_or_404(Entry, pk=pk), request.POST.get("status")
    if status not in dict(Entry.STATUS_CHOICES):
        return JsonResponse({"ok": False, "message": "Unknown status."}, status=400)
    services.moderate(Entry.objects.filter(pk=entry.pk), status)
    label = dict(Entry.STATUS_CHOICES)[status]
    if "application/json" in request.headers.get("Accept", ""):
        return JsonResponse({"ok": True, "status": status, "label": label, "counts": _counts()})
    messages.success(request, f"{entry.display_name}: {label.lower()}.")
    return _back(request, panel_url("all"))


@entry_page
@require_POST
def entry_action(request):
    """One action on the chosen entries: a status, a mark, the reports, or deleting them."""
    chosen = Entry.objects.filter(pk__in=[pk for pk in request.POST.getlist("entry") if pk.isdigit()])
    action, words = request.POST.get("action"), panel_setting("words")
    count = chosen.count()

    def told(number):
        return f"{number} {words['entry'] if number == 1 else words['entries']}"

    if not count:
        messages.warning(request, f"Choose at least one {words['entry']} first.")
    elif action in dict(Entry.STATUS_CHOICES):
        messages.success(request, f"{told(services.moderate(chosen, action))} now {dict(Entry.STATUS_CHOICES)[action].lower()}.")
    elif action == "dismiss_reports":
        number = services.dismiss_reports(chosen)
        messages.success(request, f"{number} report{'' if number == 1 else 's'} dismissed.")
    elif action == "verify_proof":
        messages.success(request, f"Proof verified on {services.set_proof_verified(chosen, True)} of {count}. "
                                  f"One without a proof picture is skipped.")
    elif action == "unverify_proof":
        messages.success(request, f"The verified mark is off {told(services.set_proof_verified(chosen, False))}.")
    elif action == "delete":
        if not request.user.has_perm("keel_reviews.delete_entry"):
            raise PermissionDenied
        reviewers = set(chosen.values_list("reviewer_id", flat=True))
        chosen.delete()
        services.recount(reviewers)
        messages.success(request, f"{told(count)} deleted.")
    else:
        messages.warning(request, "Choose what to do first.")
    return _back(request, panel_url("all"))


class EntryForm(forms.ModelForm):
    class Meta:
        model = Entry
        fields = ("status", "first_name", "last_name", "body", "best_part", "weakest_part")
        widgets = {"status": forms.RadioSelect, "body": forms.Textarea(attrs={"rows": 8}),
                   "best_part": forms.Textarea(attrs={"rows": 2}), "weakest_part": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["status"].choices = Entry.STATUS_CHOICES
        self.fields["body"].label = "Text"
        # The two short parts only where the author's form asked for them, or an old entry carries one.
        rules = services.get_profile(self.instance.profile) or {}
        for name in ("best_part", "weakest_part"):
            if not rules.get("best_weakest") and not getattr(self.instance, name):
                del self.fields[name]


OfficialReplyFormSet = forms.inlineformset_factory(
    Entry, OfficialReply, fields=("kind", "name", "body"), extra=1, max_num=len(OfficialReply.KIND_CHOICES),
    widgets={"body": forms.Textarea(attrs={"rows": 4})})


def _pictures(entry) -> dict:
    """The stored pictures as data addresses: one that is not approved, and any proof, has no address of its own."""
    drawn = {EntryImage.PUBLIC: [], EntryImage.PROOF: []}
    for image in entry.images.all():
        drawn[image.kind].append({"src": f"data:image/webp;base64,{base64.b64encode(bytes(image.data)).decode()}",
                                  "width": image.width, "height": image.height})
    return drawn


@entry_page
def entry_edit(request, pk):
    entry = get_object_or_404(_rows(Entry.objects.all()), pk=pk)
    before = entry.status
    used = set(entry.official_replies.values_list("kind", flat=True))
    free = [kind for kind, _label in OfficialReply.KIND_CHOICES if kind not in used]
    form = EntryForm(request.POST or None, instance=entry)
    replies = OfficialReplyFormSet(request.POST or None, instance=entry, prefix="official",
                                   initial=[{"kind": kind} for kind in free[:1]])
    if request.method == "POST" and form.is_valid() and replies.is_valid():
        with transaction.atomic():
            entry = form.save()
            replies.save()
            if entry.status != before:
                services.moderate(Entry.objects.filter(pk=entry.pk), entry.status)
        messages.success(request, f"The {panel_setting('words')['entry']} by {entry.display_name} is saved.")
        return redirect(panel_url("entry", entry.pk))
    # A refused form leaves the typed values on the instance; the side column shows the stored ones.
    stored = _dress(_rows(Entry.objects.filter(pk=pk)))[0]
    return _render(request, "keel_reviews/panel/entry.html", {
        "page_title": f"{capfirst(panel_setting('words')['entry'])} by {stored.display_name}", "entry": stored,
        "form": form, "replies": replies, "pictures": _pictures(stored),
        "answers": _dress(_rows(stored.replies.all())), "here": request.get_full_path(), "back_url": panel_url("all"),
        "may_delete": request.user.has_perm("keel_reviews.delete_entry"),
        "may_edit_people": request.user.has_perm("keel_reviews.change_reviewer"),
    })


PEOPLE = [("", "Everyone"), ("verified", "Email verified"), ("unverified", "Not verified"), ("blocked", "Blocked")]


@people_page
def people_list(request):
    rows, search, state = Reviewer.objects.all(), request.GET.get("q", "").strip(), request.GET.get("state", "")
    for word in search.split():
        rows = rows.filter(Q(email__icontains=word) | Q(first_name__icontains=word) | Q(last_name__icontains=word))
    if state == "blocked":
        rows = rows.filter(blocked=True)
    elif state in {"verified", "unverified"}:
        rows = rows.filter(email_verified_at__isnull=state == "unverified")
    else:
        state = ""
    words = panel_setting("words")
    page_obj = Paginator(rows.annotate(entry_count=Count("entries")).order_by("-created_at", "pk"),
                         PAGE_SIZE).get_page(request.GET.get("page"))
    asked = {key: value for key, value in (("q", search), ("state", state)) if value}
    return _render(request, "keel_reviews/panel/people.html", {
        "page_title": capfirst(words["people"]), "page_obj": page_obj, "asked": asked, "states": PEOPLE,
        "page_subtitle": f"One row per email address. A blocked one's new {words['entries']} go to spam.",
        "query": urlencode(asked), "filtered": bool(asked), "here": request.get_full_path(),
    })


class ReviewerForm(forms.ModelForm):
    class Meta:
        model = Reviewer
        fields = ("first_name", "last_name", "blocked")


@people_page
def person_edit(request, pk):
    person = get_object_or_404(Reviewer, pk=pk)
    form = ReviewerForm(request.POST or None, instance=person)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"{person.email} is saved.")
        return redirect(panel_url("person", person.pk))
    stored = Reviewer.objects.get(pk=pk)
    page_obj = Paginator(stored.entries.order_by("-created_at", "pk"), PAGE_SIZE).get_page(request.GET.get("page"))
    entries = _dress(_rows(Entry.objects.filter(pk__in=[row.pk for row in page_obj])).order_by("-created_at", "pk"))
    return _render(request, "keel_reviews/panel/person.html", {
        "page_title": f"{stored.first_name} {stored.last_name}", "page_pretitle": capfirst(panel_setting("words")["people"]),
        "person": stored, "form": form, "entries": entries, "page_obj": page_obj, "query": "",
        "here": request.get_full_path(), "back_url": panel_url("people"),
        "may_delete": request.user.has_perm("keel_reviews.delete_reviewer"),
        "may_edit_entries": request.user.has_perm("keel_reviews.change_entry"),
    })


@people_page
@require_POST
def person_block(request, pk):
    person = get_object_or_404(Reviewer, pk=pk)
    person.blocked = request.POST.get("blocked") == "1"
    person.save(update_fields=["blocked", "updated_at"])
    messages.success(request, f"{person.email} is {'blocked' if person.blocked else 'no longer blocked'}.")
    return _back(request, panel_url("people"))


@people_page
@require_POST
def person_delete(request, pk):
    if not request.user.has_perm("keel_reviews.delete_reviewer"):
        raise PermissionDenied
    person = get_object_or_404(Reviewer, pk=pk)
    email = person.email
    person.delete()
    messages.success(request, f"{email} and everything they wrote is deleted.")
    return redirect(panel_url("people"))
