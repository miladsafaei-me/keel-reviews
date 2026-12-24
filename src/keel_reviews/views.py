"""The four public addresses (urls.py): submit, list, vote and the verification landing.

Every answer of all four, an error included, is noindex and never cached. Submit and vote take no CSRF token: both are anonymous (never
tied to a signed-in session), so a forged post can do no more than any visitor, and the page that holds the form
can stay cacheable without a cookie. The anti-spam gate (keel_web.antispam) stops the rest.
"""

from __future__ import annotations

from functools import wraps

from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from keel_web import antispam

from . import fields, services
from .conf import setting

NOINDEX = "noindex, nofollow"


def noindex(view):
    """Outermost on every view here, so a refused method carries the header too."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        response = view(*args, **kwargs)
        response["X-Robots-Tag"] = NOINDEX
        return response

    return wrapped


@csrf_exempt
@noindex
@never_cache
@require_POST
def submit(request):
    status, payload = services.submit(request)
    return JsonResponse(payload, status=status)


@csrf_exempt
@noindex
@never_cache
@require_POST
def vote(request, entry_id):
    status, payload = services.vote(request, entry_id)
    return JsonResponse(payload, status=status)


@noindex
@never_cache
@require_GET
def entries(request):
    """``?target=<token>&page=<n>&sort=oldest|newest|highest|lowest|helpful&stars=<1 to 5>&verified=1``,
    plus ``form=1`` for the form's fields and a fresh anti-spam bundle (form token and captcha), for a page that is
    static or came from a cache. ``?latest=<1 to 12>`` instead gives the newest rated entries of the declared pages."""
    if request.GET.get("latest", "").isdecimal():
        return JsonResponse({"ok": True, **services.latest(
            min(max(1, int(request.GET["latest"][:3])), 12), samples=services.shows_samples(request))})
    try:
        content_type, object_id, _name, profile = services.resolve_target(request.GET.get("target"))
    except services.BadTarget:
        return JsonResponse({"ok": False, "message": "Unknown target."}, status=400)
    try:
        number = int(request.GET.get("page", 1))
    except ValueError:
        number = 1
    stars = request.GET.get("stars")
    payload = {"ok": True, **services.page(
        content_type, object_id, profile, number=number, sort=request.GET.get("sort", "oldest"),
        stars=int(stars) if stars in ("1", "2", "3", "4", "5") else None, verified=request.GET.get("verified") == "1",
        samples=services.shows_samples(request),
    )}
    if request.GET.get("form") == "1":
        payload["form"] = fields.form_schema(profile)
        payload["antispam"] = antispam.issue()
    return JsonResponse(payload)


@noindex
@never_cache
def verify(request, token):
    reviewer = services.verify(token)
    return render(request, setting("verify_template"), {"ok": reviewer is not None, "reviewer": reviewer},
                  status=200 if reviewer else 400)
