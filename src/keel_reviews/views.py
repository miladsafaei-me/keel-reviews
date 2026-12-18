"""The three public addresses (urls.py): submit, list and the verification landing.

Submit and list answer JSON and are never cached or indexed. Submit takes no CSRF token: an entry is anonymous (never
tied to a signed-in session), so a forged post can do no more than any visitor, and the page that holds the form
can stay cacheable without a cookie. The anti-spam gate (keel_web.antispam) stops the rest.
"""

from __future__ import annotations

from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from keel_web import antispam

from . import services
from .conf import setting

NOINDEX = "noindex, nofollow"


def _json(payload: dict, status: int = 200) -> JsonResponse:
    response = JsonResponse(payload, status=status)
    response["X-Robots-Tag"] = NOINDEX
    return response


@csrf_exempt
@never_cache
@require_POST
def submit(request):
    status, payload = services.submit(request)
    return _json(payload, status)


@never_cache
@require_GET
def entries(request):
    """``?target=<token>&page=<n>&sort=oldest|newest``, plus ``form=1`` for a fresh anti-spam bundle (form token
    and captcha) when the page holding the form came from a cache."""
    try:
        content_type, object_id, _name, _profile = services.resolve_target(request.GET.get("target"))
    except services.BadTarget:
        return _json({"ok": False, "message": "Unknown target."}, 400)
    try:
        number = int(request.GET.get("page", 1))
    except ValueError:
        number = 1
    sort = "newest" if request.GET.get("sort") == "newest" else "oldest"
    payload = {"ok": True, **services.page(content_type, object_id, number=number, sort=sort)}
    if request.GET.get("form") == "1":
        payload["antispam"] = antispam.issue()
    return _json(payload)


@never_cache
def verify(request, token):
    reviewer = services.verify(token)
    response = render(request, setting("verify_template"), {"ok": reviewer is not None, "reviewer": reviewer},
                      status=200 if reviewer else 400)
    response["X-Robots-Tag"] = NOINDEX
    return response
