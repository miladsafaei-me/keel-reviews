"""Everything the views, the template tag and the admin share: signed targets, the approved thread, a submission,
the verification link and moderation.

A page never names its target in the clear. It carries a signed token ("app_label.model|pk|profile"), so a visitor
can only comment where the host put a form, and only under a profile the host declared for that model.
"""

from __future__ import annotations

import hashlib
import ipaddress
import logging

from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.core import signing
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import Count, F, Prefetch, Q
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _

from keel_web import antispam

from . import fields
from .conf import customer_check, mail_sender, pages as declared_pages, profile as get_profile, setting
from .models import Entry, EntryImage, EntryVote, Page, Reviewer

log = logging.getLogger(__name__)

TARGET_SALT = "keel_reviews.target"
VERIFY_SALT = "keel_reviews.verify"

# The orders the list endpoint takes. An entry without stars comes last in both star orders.
SORTS = {
    "oldest": ("created_at",),
    "newest": ("-created_at",),
    "highest": (F("rating").desc(nulls_last=True), "-created_at"),
    "lowest": (F("rating").asc(nulls_last=True), "-created_at"),
    "helpful": ("-helpful_count", "-created_at"),
}
SCHEMA_REVIEWS = 10
PAGE_PREFIX = "page:"
PAGE_MODEL = "keel_reviews.page"


class BadTarget(Exception):
    """The token is missing, tampered, or names a model its profile does not allow."""


def _model_key(obj) -> str:
    return f"{obj._meta.app_label}.{obj._meta.model_name}"


def target_token(obj, profile_name: str) -> str:
    """The signed reference a form and the list endpoint carry for ``obj`` under ``profile_name``."""
    profile = get_profile(profile_name)
    if profile is None:
        raise BadTarget(f"No KEEL_REVIEWS profile named {profile_name!r}")
    if _model_key(obj) not in profile["targets"]:
        raise BadTarget(f"Profile {profile_name!r} does not take {_model_key(obj)}")
    return signing.Signer(salt=TARGET_SALT).sign(f"{_model_key(obj)}|{obj.pk}|{profile_name}")


def page_target(path: str):
    """What ``resolve_target`` gives, for a page declared in ``KEEL_REVIEWS["pages"]``. The path needs no signature:
    it only ever names one of the declared pages, each with its own profile."""
    declared = declared_pages().get(path)
    profile = get_profile(declared["profile"]) if declared else None
    if profile is None or PAGE_MODEL not in profile["targets"]:
        raise BadTarget("Undeclared page")
    page, _created = Page.objects.get_or_create(path=path, defaults={"title": declared["title"]})
    if page.title != declared["title"]:
        Page.objects.filter(pk=page.pk).update(title=declared["title"])
    return ContentType.objects.get_for_model(Page), str(page.pk), declared["profile"], profile


def resolve_target(token: str):
    """(content type, object id, profile name, profile) for a token or a "page:<path>" name, or BadTarget."""
    if (token or "").startswith(PAGE_PREFIX):
        return page_target(token[len(PAGE_PREFIX):])
    try:
        raw = signing.Signer(salt=TARGET_SALT).unsign(token or "")
        model_key, object_id, profile_name = raw.split("|")
    except (signing.BadSignature, ValueError):
        raise BadTarget("Bad target token")
    profile = get_profile(profile_name)
    if profile is None or model_key not in profile["targets"]:
        raise BadTarget("The target's profile is gone")
    app_label, model = model_key.split(".")
    try:
        content_type = ContentType.objects.get_by_natural_key(app_label, model)
    except ContentType.DoesNotExist:
        raise BadTarget("Unknown model")
    return content_type, object_id, profile_name, profile


def _target_filter(content_type, object_id) -> Q:
    return Q(content_type=content_type, object_id=str(object_id))


def approved(content_type, object_id, *, samples: bool = False):
    """The entries a visitor may see. ``samples`` adds the sample ones, for a request ``shows_samples`` said yes to."""
    rows = Entry.objects.filter(_target_filter(content_type, object_id), status=Entry.APPROVED)
    return rows if samples else rows.filter(is_sample=False)


def shows_samples(request) -> bool:
    """Whether this request may see sample entries: a signed-in staff member's only. An invented review must never
    reach a visitor, so there is no setting that widens this."""
    user = getattr(request, "user", None)
    return bool(user is not None and user.is_authenticated and user.is_active and user.is_staff)


def _with_card_data(entries):
    """The queryset with everything a card reads, so a thread costs the same queries whatever its length."""
    return entries.with_votes().select_related("reviewer").prefetch_related(
        Prefetch("images", queryset=EntryImage.published.all(), to_attr="prefetched_images"), "official_replies")


def thread(obj, *, newest_first: bool = False, limit: int | None = None, samples: bool = False) -> tuple[list, int]:
    """The approved entries of ``obj``: (top-level entries each with ``approved_replies``, count of all of them)."""
    content_type = ContentType.objects.get_for_model(obj)
    rows = list(_with_card_data(approved(content_type, obj.pk, samples=samples)))
    replies: dict[int, list] = {}
    for row in rows:
        if row.parent_id:
            replies.setdefault(row.parent_id, []).append(row)
    top = [row for row in rows if not row.parent_id]
    if newest_first:
        top.reverse()
    for row in top:
        row.approved_replies = replies.get(row.pk, [])
    return (top[:limit] if limit else top), len(rows)


def summary(entries, profile) -> dict:
    """The block above a list of reviews: how many carry stars, their average, the count per star from 5 down to 1,
    and each criterion's average. ``entries`` are the approved top-level ones; ``average`` is None without stars."""
    ratings, scores = [], {}
    for entry in entries:
        if entry.rating:
            ratings.append(entry.rating)
        for key, score in entry.scores.items():
            scores.setdefault(key, []).append(score)
    rated = len(ratings)
    return {
        "rated": rated,
        "average": round(sum(ratings) / rated, 1) if rated else None,
        "stars": [
            {"star": star, "count": ratings.count(star), "percent": round(100 * ratings.count(star) / rated) if rated else 0}
            for star in reversed(fields.STARS)
        ],
        "criteria": [
            {"key": key, "label": str(label), "average": round(sum(scores[key]) / len(scores[key]), 1)}
            for key, label in profile["criteria"] if key in scores
        ],
    }


def schema(entries, numbers: dict, profile) -> dict | None:
    """The ``aggregateRating`` and ``review`` properties for the host's own JSON-LD node of the target, from what the
    page shows (``numbers`` is ``summary``). None without stars, when the profile names no schema type (news), or when
    a sample is among them."""
    if not profile["schema"] or not numbers["rated"] or any(entry.is_sample for entry in entries):
        return None
    scale = {"bestRating": 5, "worstRating": 1}
    return {
        "aggregateRating": {"@type": "AggregateRating", "ratingValue": numbers["average"],
                            "reviewCount": numbers["rated"], **scale},
        "review": [
            {
                "@type": "Review",
                "author": {"@type": "Person", "name": entry.display_name},
                "datePublished": entry.created_at.date().isoformat(),
                "reviewBody": entry.body,
                "reviewRating": {"@type": "Rating", "ratingValue": entry.rating, **scale},
            }
            for entry in [entry for entry in entries if entry.rating][:SCHEMA_REVIEWS]
        ],
    }


def serialize(entry: Entry) -> dict:
    """An entry as the list endpoint sends it. Never carries the email address."""
    return {
        "id": entry.pk,
        "name": entry.display_name,
        "initials": entry.initials,
        "body": entry.body,
        "created": entry.created_at.isoformat(),
        "verified": entry.reviewer.is_verified,
        "rating": entry.rating,
        "criteria": entry.criteria,
        "facts": entry.facts,
        "brokers": entry.trades_with,
        "deposit": entry.deposit_label,
        "best_part": entry.best_part,
        "weakest_part": entry.weakest_part,
        "images": [
            {"url": image.file.url, "thumb": image.thumb.url, "width": image.width, "height": image.height}
            for image in entry.shown_images
        ],
        "proof_verified": entry.proof_verified_at is not None,
        "customer": str(setting("customer_label")) if entry.customer else "",
        "helpful": entry.helpful_count,
        "official": [
            {"kind": reply.kind, "label": str(reply.get_kind_display()), "name": reply.name, "body": reply.body,
             "created": reply.created_at.isoformat()}
            for reply in entry.official_replies.all()
        ],
        "replies": [serialize(reply) for reply in getattr(entry, "approved_replies", [])],
    }


def page(content_type, object_id, profile, *, number: int = 1, sort: str = "oldest", stars: int | None = None,
         verified: bool = False, samples: bool = False) -> dict:
    """One page of the approved top-level entries, each with its approved replies. ``stars`` and ``verified`` narrow
    the entries; ``count`` and ``summary`` always describe all of them, ``matches`` the narrowed ones."""
    size = setting("page_size")
    base = approved(content_type, object_id, samples=samples)
    every_top = base.filter(parent__isnull=True)
    top = every_top
    if stars:
        top = top.filter(rating=stars)
    if verified:
        top = top.filter(reviewer__email_verified_at__isnull=False)
    total_top = top.count()
    top = _with_card_data(top).order_by(*SORTS.get(sort, SORTS["oldest"]))
    pages = max(1, -(-total_top // size))
    number = min(max(1, number), pages)
    rows = list(top[(number - 1) * size: number * size])
    replies: dict[int, list] = {}
    for reply in _with_card_data(base.filter(parent_id__in=[row.pk for row in rows])):
        replies.setdefault(reply.parent_id, []).append(reply)
    for row in rows:
        row.approved_replies = replies.get(row.pk, [])
    numbers = summary(every_top.only("rating", "scores"), profile)
    return {
        "count": base.count(),
        "matches": total_top,
        "summary": numbers,
        "schema": schema(rows, numbers, profile),
        "page": number,
        "pages": pages,
        "samples": base.filter(is_sample=True).count() if samples else 0,
        "entries": [serialize(row) for row in rows],
    }


def newest_per_target(base, limit: int) -> list:
    """``limit`` entries of ``base`` for a slider: the newest of every target first, then every target's second, so one
    busy page does not fill it. Whatever the stars, so it never picks only the good ones."""
    turns: dict[tuple, int] = {}
    order = []
    for pk, content_type, object_id in base.order_by("-created_at").values_list("pk", "content_type_id", "object_id")[:500]:
        turn = turns[(content_type, object_id)] = turns.get((content_type, object_id), 0) + 1
        order.append((turn, len(order), pk))
    chosen = [pk for _turn, _place, pk in sorted(order)[:limit]]
    rows = {row.pk: row for row in _with_card_data(Entry.objects.filter(pk__in=chosen))}
    return [rows[pk] for pk in chosen if pk in rows]


def latest_of(profile_name: str, targets, limit: int, *, samples: bool = False) -> list:
    """The slider's entries for a host that draws it on the server, each with its ``target``. ``targets`` are the
    querysets of what the public may open, one per model of the profile."""
    base = Entry.objects.filter(profile=profile_name, status=Entry.APPROVED, parent__isnull=True)
    if not samples:
        base = base.filter(is_sample=False)
    shown = {}
    for queryset in targets:
        content_type = ContentType.objects.get_for_model(queryset.model)
        keys = set(base.filter(content_type=content_type).values_list("object_id", flat=True))
        shown.update({(content_type.pk, str(row.pk)): row for row in queryset.filter(pk__in=keys)})
    allowed = Q(pk__in=[])
    for content_type in {key[0] for key in shown}:
        allowed |= Q(content_type=content_type, object_id__in=[key[1] for key in shown if key[0] == content_type])
    rows = newest_per_target(base.filter(allowed), limit)
    for row in rows:
        row.target = shown[(row.content_type_id, row.object_id)]
    return rows


def latest(limit: int, *, samples: bool = False) -> dict:
    """The newest approved entries with stars from the declared pages, each with its page's title and path: the
    slider a home page shows (``newest_per_target``)."""
    titles = {path: page["title"] for path, page in declared_pages().items()}
    content_type = ContentType.objects.get_for_model(Page)
    pages = {str(row.pk): row for row in Page.objects.filter(path__in=titles)}
    base = Entry.objects.filter(content_type=content_type, object_id__in=pages, status=Entry.APPROVED,
                                parent__isnull=True, rating__isnull=False)
    if not samples:
        base = base.filter(is_sample=False)
    rows = newest_per_target(base, limit)
    return {"count": base.count(), "samples": base.filter(is_sample=True).count() if samples else 0, "entries": [
        {**serialize(row), "page": {"title": titles[pages[row.object_id].path], "url": pages[row.object_id].path}}
        for row in rows]}


def _clean_name(value) -> str:
    return " ".join(str(value or "").split())[: setting("name_max")]


def _ip_hash(ip: str) -> str:
    return hashlib.sha256(f"{settings.SECRET_KEY}|{ip}".encode()).hexdigest()[:32] if ip else ""


def _messages() -> dict:
    return {
        "pending": _("Thanks. An editor will read it before it appears."),
        "approved": _("Thanks. Your comment is live."),
        "verify": _("We sent a link to {email}. Open it to add the Email verified mark to your comments."),
        "check": _("Check the marked fields."),
        "closed": _("This page no longer takes comments. Reload it and try again."),
        **setting("messages"),
    }


def submit(request) -> tuple[int, dict]:
    """Take one submission from ``request.POST``. Returns (HTTP status, JSON payload).

    The payload is ``{"ok", "message", "errors", "status"}``: ``errors`` maps a field name to its message
    (``__all__`` for the whole form), ``status`` is the stored entry's status when ``ok``.
    """
    data = request.POST
    text = _messages()
    try:
        content_type, object_id, profile_name, profile = resolve_target(data.get("target"))
    except BadTarget:
        return 400, {"ok": False, "message": text["closed"], "errors": {"__all__": text["closed"]}}

    first_name = _clean_name(data.get("first_name"))
    last_name = _clean_name(data.get("last_name"))
    email = str(data.get("email", "")).strip().lower()
    body = str(data.get("body", "")).strip()
    errors = {}
    if not first_name:
        errors["first_name"] = _("Enter your first name.")
    if not last_name:
        errors["last_name"] = _("Enter your last name.")
    try:
        validate_email(email)
    except ValidationError:
        errors["email"] = _("Enter a valid email address.")
    if len(body) < setting("body_min"):
        errors["body"] = _("Write your comment.")
    elif len(body) > setting("body_max"):
        errors["body"] = _("Keep your comment under {count} characters.").format(count=setting("body_max"))

    parent = None
    parent_raw = str(data.get("parent", "")).strip()
    if parent_raw:
        parent = (
            approved(content_type, object_id).filter(parent__isnull=True, pk=parent_raw).first()
            if parent_raw.isdigit() and profile["replies"] else None
        )
        if parent is None:
            errors["__all__"] = _("The comment you are replying to is gone. Reload the page.")
    # A reply is text only: stars, answers and pictures belong to a review of the page itself.
    values, uploads = {}, []
    if not parent_raw:
        values, uploads, field_errors = fields.parse(data, request.FILES, profile)
        errors.update(field_errors)
    if errors:
        return 400, {"ok": False, "message": errors.get("__all__", text["check"]), "errors": errors}

    ip = antispam.client_ip(request)
    try:
        antispam.check_submission(
            scope=setting("antispam_scope"), ip=ip, email=email,
            honeypot=data.get("website"), form_token=data.get("form_token"), elapsed=data.get("elapsed"),
            captcha_answer=data.get("captcha"), captcha_token=data.get("captcha_token"),
            ip_limit=setting("ip_limit"), email_limit=setting("email_limit"),
        )
    except antispam.SpamRejection as exc:
        return 400, {"ok": False, "message": exc.message, "errors": {exc.field: exc.message}}

    images, errors = fields.encode(uploads)
    if errors:
        return 400, {"ok": False, "message": next(iter(errors.values())), "errors": errors}

    with transaction.atomic():
        reviewer, _created = Reviewer.objects.select_for_update().get_or_create(
            email=email, defaults={"first_name": first_name, "last_name": last_name},
        )
        if (reviewer.first_name, reviewer.last_name) != (first_name, last_name):
            reviewer.first_name, reviewer.last_name = first_name, last_name
            reviewer.save(update_fields=["first_name", "last_name", "updated_at"])
        if reviewer.blocked:
            status = Entry.SPAM
        # Trust covers words, not pictures: an editor looks at every public picture before it has an address.
        elif reviewer.is_trusted and not any(image["kind"] == EntryImage.PUBLIC for image in images):
            status = Entry.APPROVED
        else:
            status = Entry.PENDING
        entry = Entry.objects.create(
            content_type=content_type, object_id=str(object_id), profile=profile_name, reviewer=reviewer,
            parent=parent, first_name=first_name, last_name=last_name, body=body, status=status,
            ip_hash=_ip_hash(ip), approved_at=timezone.now() if status == Entry.APPROVED else None, **values,
        )
        if not reviewer.blocked:
            mark_customer(reviewer, [entry])
            for image in images:
                EntryImage.objects.create(entry=entry, **image)
        if status == Entry.APPROVED:
            recount([reviewer.pk])

    if status == Entry.PENDING:
        notify(request, entry)
    message = text["approved"] if status == Entry.APPROVED else text["pending"]
    if not reviewer.is_verified and not reviewer.blocked and send_verification(request, reviewer, entry):
        message = f"{message} {text['verify'].format(email=email)}"
    return 200, {"ok": True, "message": message, "errors": {}, "status": "approved" if status == Entry.APPROVED else "pending"}


def mark_customer(reviewer: Reviewer, entries) -> None:
    """Put the customer mark on ``entries`` when the host's ``customer_check`` says so. An unconfirmed address never
    gets one. A failing check costs the mark, not the comment."""
    check = customer_check()
    if check is None or not reviewer.is_verified:
        return
    for entry in entries:
        try:
            customer = bool(check(reviewer.email, entry.target))
        except Exception:  # noqa: BLE001
            log.exception("keel_reviews: the customer check failed")
            return
        if customer != entry.customer:
            entry.customer = customer
            Entry.objects.filter(pk=entry.pk).update(customer=customer, updated_at=timezone.now())


def notify(request, entry: Entry) -> bool:
    """Mail the host's ``notify`` addresses that an entry waits, with a link to it in the admin."""
    addresses = setting("notify")
    if not addresses:
        return False
    try:
        antispam.rate_limit_global("review-notify", *setting("notify_limit"), "")
    except antispam.SpamRejection:
        return False
    try:
        from .panel import panel_url  # here, because panel.py reads this module

        path = panel_url("entry", entry.pk) or reverse("admin:keel_reviews_entry_change", args=[entry.pk])
        origin = setting("site_url")
        target = str(entry.target)
        context = {"entry": entry, "target_title": target,
                   "admin_url": origin.rstrip("/") + path if origin else request.build_absolute_uri(path)}
        for address in addresses:
            mail_sender()(subject=_("New comment to approve: {page}").format(page=target), to=address,
                          template=setting("notify_email_template"), context=context)
    except Exception:  # noqa: BLE001 - a mail failure must not lose the comment
        log.exception("keel_reviews: the notice about entry %s failed", entry.pk)
        return False
    return True


def verify_token(reviewer: Reviewer) -> str:
    return signing.dumps({"r": reviewer.pk, "e": reviewer.email}, salt=VERIFY_SALT)


def verify_url(request, reviewer: Reviewer) -> str:
    path = reverse("keel_reviews:verify", kwargs={"token": verify_token(reviewer)})
    origin = setting("site_url")
    return origin.rstrip("/") + path if origin else request.build_absolute_uri(path)


def send_verification(request, reviewer: Reviewer, entry: Entry | None = None) -> bool:
    """Email the verification link, at most once per ``verify_resend_seconds``. True when a link went out."""
    now = timezone.now()
    gap = setting("verify_resend_seconds")
    if reviewer.verify_sent_at and (now - reviewer.verify_sent_at).total_seconds() < gap:
        return False
    target = entry.target if entry is not None else None
    context = {
        "first_name": reviewer.first_name,
        "verify_url": verify_url(request, reviewer),
        "verify_days": setting("verify_max_age") // 86400,
        "target_title": str(target) if target is not None else "",
        "target_url": request.build_absolute_uri(target.get_absolute_url())
        if target is not None and hasattr(target, "get_absolute_url") else "",
    }
    try:
        mail_sender()(subject=_("Confirm your email address"), to=reviewer.email,
                      template=setting("verify_email_template"), context=context)
    except Exception:  # noqa: BLE001 - a mail failure must not lose the comment
        log.exception("keel_reviews: the verification email to reviewer %s failed", reviewer.pk)
        return False
    Reviewer.objects.filter(pk=reviewer.pk).update(verify_sent_at=now)
    return True


def verify(token: str) -> Reviewer | None:
    """Mark the reviewer of a verification token verified. None when the token is bad, expired or outdated."""
    try:
        data = signing.loads(token, salt=VERIFY_SALT, max_age=setting("verify_max_age"))
    except signing.BadSignature:
        return None
    reviewer = Reviewer.objects.filter(pk=data.get("r"), email=data.get("e")).first()
    if reviewer is None:
        return None
    if reviewer.email_verified_at is None:
        reviewer.email_verified_at = timezone.now()
        reviewer.save(update_fields=["email_verified_at", "updated_at"])
        mark_customer(reviewer, reviewer.entries.all())
    return reviewer


def recount(reviewer_ids) -> None:
    """Store each reviewer's number of approved entries (the trust rule reads it)."""
    counts = dict(
        Reviewer.objects.filter(pk__in=list(reviewer_ids))
        .annotate(n=Count("entries", filter=Q(entries__status=Entry.APPROVED, entries__is_sample=False)))
        .values_list("pk", "n")
    )
    for pk, n in counts.items():
        Reviewer.objects.filter(pk=pk).update(approved_count=n)


@transaction.atomic
def moderate(entries, status: str) -> int:
    """Set ``status`` on every entry of the queryset, keep the reviewers' approved counts true, and put public
    pictures on the site or take them off it. All of it or none: a picture that cannot be stored changes no status."""
    rows = list(entries)
    now = timezone.now()
    for row in rows:
        row.status = status
        row.updated_at = now
        if status == Entry.APPROVED and row.approved_at is None:
            row.approved_at = now
    Entry.objects.bulk_update(rows, ["status", "approved_at", "updated_at"])
    recount({row.reviewer_id for row in rows})
    for image in EntryImage.objects.filter(entry__in=[row.pk for row in rows], kind=EntryImage.PUBLIC).iterator():
        image.publish() if status == Entry.APPROVED else image.unpublish()
    return len(rows)


def set_proof_verified(entries, verified: bool) -> int:
    """Put the "Proof verified" mark on the entries that carry a proof picture, or take it off. Returns how many
    entries it reached; one without a proof is left alone, so the mark always has something behind it."""
    if verified:
        entries = entries.filter(pk__in=EntryImage.objects.filter(kind=EntryImage.PROOF).values("entry"))
    ids = list(entries.values_list("pk", flat=True))
    return Entry.objects.filter(pk__in=ids).update(
        proof_verified_at=timezone.now() if verified else None, updated_at=timezone.now())


def _voter(ip: str, entry_id: int) -> str:
    """The visitor as a one-way code that is different on every entry. An IPv6 home owns a whole /64, so the code is
    made from that part; otherwise one person could vote without end."""
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return ""
    if address.version == 6:
        mapped = address.ipv4_mapped
        address = mapped or ipaddress.ip_network((address, 64), strict=False).network_address
    return hashlib.sha256(f"{settings.SECRET_KEY}|vote|{entry_id}|{address}".encode()).hexdigest()[:32]


def vote(request, entry_id: int) -> tuple[int, dict]:
    """Take one "helpful" or "report" from ``request.POST``: ``kind``, and ``on=0`` to take a helpful vote back.
    Returns (HTTP status, JSON payload)."""
    kind, on = request.POST.get("kind"), request.POST.get("on") != "0"
    refused = {"ok": False, "message": _("That did not work. Reload the page and try again.")}
    # Browsers name the page a request comes from; another site must not vote with its visitors.
    if request.headers.get("Sec-Fetch-Site") == "cross-site":
        return 403, refused
    entry = Entry.objects.filter(pk=entry_id, status=Entry.APPROVED).first()
    if entry is not None and entry.is_sample and not shows_samples(request):
        entry = None
    ip = antispam.client_ip(request)
    voter = _voter(ip, entry_id)
    if entry is None or not voter or kind not in dict(EntryVote.KIND_CHOICES):
        return 400, refused
    try:
        antispam.rate_limit_ip("review-vote", ip, *setting("vote_limit"),
                               _("That is a lot of votes. Wait a few minutes and try again."))
    except antispam.SpamRejection as exc:
        return 429, {"ok": False, "message": exc.message}
    if on:
        EntryVote.objects.get_or_create(entry=entry, kind=kind, voter=voter)
    elif kind == EntryVote.HELPFUL:
        EntryVote.objects.filter(entry=entry, kind=kind, voter=voter).delete()
    if kind == EntryVote.REPORT:
        return 200, {"ok": True, "message": _("Thanks. An editor will look at it.")}
    return 200, {"ok": True, "message": "", "on": on,
                 "helpful": EntryVote.objects.filter(entry=entry, kind=EntryVote.HELPFUL).count()}


def dismiss_reports(entries) -> int:
    """Drop the reports of the entries an editor looked at and kept."""
    return EntryVote.objects.filter(entry__in=entries.values("pk"), kind=EntryVote.REPORT).delete()[0]
