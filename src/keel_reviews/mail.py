"""The default mail sender: plain text through Django's send_mail. A host with its own branded emails names its
sender in ``KEEL_REVIEWS["send_mail"]`` instead; it is called with the same keyword arguments."""

from __future__ import annotations

from django.conf import settings
from django.core.mail import send_mail
from django.template.loader import render_to_string


def default_send(*, subject: str, to: str, template: str, context: dict | None = None, **_ignored) -> int:
    body = render_to_string(f"{template}.txt", context or {})
    return send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [to])
