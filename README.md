# keel-reviews

Comments and reviews on any page of a Django site: news stories, broker and prop firm
reviews, product landings. One engine, one profile per page type. Built for the
SignalBots financial sites and the magazine family (2026-12-18); the approved design
and its phase list live in the PropFirmTech handoff of that date.

**Phase 1 of the package (v0.1):** entries on any model, first and last name, email
verification with an "Email verified" mark, one level of replies, a trust rule, a
moderation queue in the Django admin, the anti-spam gate of `keel_web.antispam`.
Stars, criteria, experience questions, images, brokers and deposit bands, helpful
votes, sorting by score, official replies and JSON-LD come in later versions.

## Install

```
keel-reviews @ git+https://github.com/miladsafaei-me/keel-reviews@v0.1.0
keel-web[antispam] @ git+https://github.com/miladsafaei-me/keel-web@v0.15.0
```

```python
INSTALLED_APPS += ["django.contrib.contenttypes", "keel_reviews"]

KEEL_REVIEWS = {
    "profiles": {
        # The models an entry of this profile may hang off ("app_label.model", lower case).
        "news": {"targets": ["keel_cms.newspost", "keel_cms.post"]},
    },
}
```

```python
# urls.py: the three public addresses, at the site root
path("", include("keel_reviews.urls")),
```

```python
# admin.py: the moderation queue, on the host's own admin site
from keel_reviews.admin import register
register(admin.site)
```

Then `python manage.py migrate keel_reviews`.

## Addresses

| Address | What |
|---|---|
| `POST /api/reviews/submit` | One entry. JSON back: `ok`, `message`, `errors` (field to message, `__all__` for the form), `status` (`pending` or `approved`) |
| `GET /api/reviews/list?target=&page=&sort=oldest\|newest` | One page of approved entries with their replies, never an email address. `form=1` adds `antispam`, a fresh form token and captcha |
| `/reviews/verify/<token>` | The link in the verification email. Renders `verify_template` with `ok` and `reviewer` |

Every answer is `no-cache` and `X-Robots-Tag: noindex, nofollow`. Submit takes no CSRF
token: an entry is anonymous, so the page holding the form can stay cacheable.

## The form

The host writes its own markup and script under its own prefix. The POST fields:

| Field | What |
|---|---|
| `target` | The signed token from the template tag. Names the model, the key and the profile |
| `first_name`, `last_name`, `email`, `body` | Required. The email is never shown |
| `parent` | Optional, the id of an approved top-level entry to reply to |
| `website` | The honeypot, hidden and empty |
| `form_token`, `captcha_token` | From `antispam` of `GET /api/reviews/list?form=1` (or `keel_web.antispam.issue()` on an uncached page) |
| `captcha` | The answer to the sum (`antispam.captcha.image`, a PNG data URI) |
| `elapsed` | Milliseconds from the form becoming usable to the submit |

```django
{% load keel_reviews %}
{% keel_reviews_thread post "news" as reviews %}
{{ reviews.count }} comments
{% for entry in reviews.entries %}
  {{ entry.display_name }} {% if entry.reviewer.is_verified %}Email verified{% endif %}
  {{ entry.body|linebreaksbr }}
  {% for reply in entry.approved_replies %}...{% endfor %}
{% endfor %}
<input type="hidden" name="target" value="{{ reviews.target }}">
```

`display_name` is the first name and the initial of the last ("Milad S."), `initials`
the two letters for an avatar tile.

## Moderation and trust

A new entry waits as `pending`. The first submission from an unverified address
sends the verification link (at most one per `verify_resend_seconds`). A reviewer
whose email is verified and who has `trust_after` approved entries (default 2) is
trusted: their next entries are approved at once. A blocked reviewer's entries are
stored as `spam` and the reviewer is told nothing.

`keel_reviews.services.moderate(queryset, status)` changes status and keeps each
reviewer's approved count true; the admin actions use it.

## Settings (`KEEL_REVIEWS`, all optional but `profiles`)

| Key | Default | What |
|---|---|---|
| `profiles` | `{}` | Profile name to `{"targets": [...], "replies": True}` |
| `trust_after` | `2` | Approved entries before a verified reviewer skips the queue. `None` turns trust off |
| `name_max`, `body_min`, `body_max` | `60`, `2`, `4000` | Field limits |
| `page_size` | `20` | Top-level entries per list page |
| `antispam_scope`, `ip_limit`, `email_limit` | `"review"`, `(5, 600)`, `(5, 3600)` | The gate's counters |
| `verify_max_age`, `verify_resend_seconds` | 7 days, 10 minutes | The verification link |
| `send_mail` | `keel_reviews.mail.default_send` | Dotted path to a callable taking `subject`, `to`, `template` (no extension), `context` |
| `verify_email_template` | `keel_reviews/email/verify` | The email; the default sender renders `<template>.txt` |
| `verify_template` | `keel_reviews/verify.html` | The landing page of the link |
| `site_url` | `""` | Origin for the link in the email; empty builds it from the request |

The email context: `first_name`, `verify_url`, `verify_days`, `target_title`, `target_url`.

## Tests

```
PYTHONPATH=src:.:../keel-web/src DJANGO_SETTINGS_MODULE=tests.settings django-admin test tests
```
