"""The host's KEEL_REVIEWS settings, with the package defaults filled in.

A host sets only what differs, for example::

    KEEL_REVIEWS = {
        "profiles": {
            "news": {"targets": ["keel_cms.newspost", "keel_cms.post"]},
        },
        "send_mail": "mysite.mail.send",
        "verify_email_template": "mysite/email/review_verify",
        "verify_template": "mysite/reviews/verify.html",
    }
"""

from __future__ import annotations

from django.conf import settings
from django.utils.module_loading import import_string
from django.utils.translation import gettext_lazy as _

DEFAULTS = {
    # One profile per page type. "targets" lists the models ("app_label.model", lower case) an entry of that
    # profile may hang off; "replies" allows one level of replies under an entry. The rest is what a top-level entry
    # may carry beside its text (PROFILE_DEFAULTS below); keel_reviews.presets has ready ones.
    "profiles": {},
    # A reviewer whose email is verified and who has this many approved entries skips the queue from then on.
    # 0 publishes every entry of a verified email at once; None keeps every entry in the queue.
    "trust_after": 2,
    # Field limits, in characters.
    "name_max": 60,
    "body_min": 2,
    "body_max": 4000,
    # The best and weakest part, in characters each.
    "part_max": 160,
    # Pictures: the size limit of one file, the longest side it is stored at, the pixel count refused before
    # decoding, and the folder of the media storage approved ones are written to.
    "image_max_mb": 5,
    "image_max_side": 1600,
    "image_max_pixels": 50_000_000,
    "image_dir": "reviews",
    # Pages with no model of their own (a static landing): path to {"title", "profile"}, a dict, a callable returning
    # one, or its dotted path. A form names such a target as "page:<path>"; only declared paths are taken.
    "pages": {},
    # Who hears about an entry that waits in the queue: a list of addresses, sent through "send_mail" with
    # "notify_email_template". At most notify_limit mails, (count, window seconds); the queue holds the rest.
    "notify": [],
    "notify_email_template": "keel_reviews/email/notify",
    "notify_limit": (20, 3600),
    # The customer mark: a callable (or its dotted path) taking the reviewer's email and the target, True for a
    # customer. Asked only about a confirmed address, so nobody borrows another person's mark. The label shows on cards.
    "customer_check": None,
    # Wordings of the answers a host wants to change: pending, approved, verify (keeps "{email}"), check, closed.
    "messages": {},
    "customer_label": _("Customer"),
    # The host's broker list, (key, label) pairs: a list, a callable returning one, or its dotted path.
    "brokers": None,
    # Deposit bands, (key, label) pairs. Keys are stored with entries; never rename a live one.
    "deposit_bands": [
        ("under_100", _("Under $100")),
        ("100_1k", _("$100 to $1k")),
        ("1k_10k", _("$1k to $10k")),
        ("over_10k", _("Over $10k")),
    ],
    # Entries per page of the list endpoint.
    "page_size": 20,
    # The anti-spam scope (keel_web.antispam counters) and its limits, (count, window seconds).
    "antispam_scope": "review",
    "ip_limit": (5, 600),
    "email_limit": (5, 3600),
    # Helpful votes and reports one network address may send, over all entries, (count, window seconds).
    "vote_limit": (30, 600),
    # The verification link: how long it works, and the shortest gap between two links to one address.
    "verify_max_age": 60 * 60 * 24 * 7,
    "verify_resend_seconds": 60 * 10,
    # The mail sender: a dotted path to a callable taking subject, to, template (a path without extension)
    # and context. The default renders "<template>.txt" and sends it as plain text with Django's send_mail.
    "send_mail": "keel_reviews.mail.default_send",
    "verify_email_template": "keel_reviews/email/verify",
    # The page the verification link lands on. It gets ok (bool) and reviewer (or None).
    "verify_template": "keel_reviews/verify.html",
    # Absolute origin for the link in the email, without a trailing slash. Empty builds it from the request.
    "site_url": "",
    # The staff pages (panel.py): what differs from PANEL_DEFAULTS below.
    "panel": {},
}

# keel-web's panel shell. A host with a shell of its own names its base template (it fills the blocks extra_head,
# page_actions, content and extra_js, and shows page_title, page_pretitle and page_subtitle) and, when that shell needs
# nothing in the context, "django.shortcuts.render".
PANEL_DEFAULTS = {
    "base_template": "keel_web_admin/base_admin.html",
    "render": "keel_web.admin_shell.context.render_panel",
    "words": {"entry": "review", "entries": "reviews", "person": "reviewer", "people": "reviewers"},
}


PROFILE_DEFAULTS = {
    "targets": [],
    "replies": True,
    # Overall stars, 1 to 5: None, "optional" or "required".
    "rating": None,
    # Stars per criterion, all optional: (key, label) pairs.
    "criteria": [],
    # Experience questions: dicts of key, label, type ("choice", "yes_no", "number"), and per type choices or
    # min and max. "required" makes one compulsory; "when": (key, value) asks it only after that earlier answer.
    "questions": [],
    # The multi-select of KEEL_REVIEWS["brokers"] plus a free "other".
    "brokers": False,
    # The deposit band.
    "deposit": False,
    # Two short fields: the best part and the weakest part.
    "best_weakest": False,
    # Pictures per entry, 0 for none. "proofs" lets the author mark some of them staff only.
    "images": 0,
    "proofs": False,
    # The schema.org type of the target, for AggregateRating and Review in JSON-LD. None (news, articles) writes none.
    "schema": None,
}


def setting(key):
    """Return ``KEEL_REVIEWS[key]`` or the package default."""
    return getattr(settings, "KEEL_REVIEWS", {}).get(key, DEFAULTS[key])


def panel_setting(key: str):
    """``KEEL_REVIEWS["panel"][key]`` or its default; the words a host leaves out keep theirs."""
    given = setting("panel").get(key)
    if key == "words":
        return {**PANEL_DEFAULTS["words"], **(given or {})}
    return PANEL_DEFAULTS[key] if given is None else given


def profile(name: str) -> dict | None:
    """One profile with its defaults, or None when the host did not declare it."""
    raw = setting("profiles").get(name)
    if raw is None:
        return None
    return {**PROFILE_DEFAULTS, **raw}


def pages() -> dict:
    source = setting("pages")
    if isinstance(source, str):
        source = import_string(source)
    return source() if callable(source) else source


def customer_check():
    check = setting("customer_check")
    return import_string(check) if isinstance(check, str) else check


def mail_sender():
    return import_string(setting("send_mail"))
