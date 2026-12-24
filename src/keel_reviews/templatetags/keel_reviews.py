"""Template tags for the host's own comment markup.

    {% load keel_reviews %}
    {% keel_reviews_thread post "news" as reviews %}
    {{ reviews.target }}   the signed token the form and the list endpoint carry
    {{ reviews.entries }}  approved top-level entries, each with .approved_replies
    {{ reviews.count }}    every approved entry, replies included
    {{ reviews.samples }}  sample entries are among them (only ever for signed-in staff)
    {{ reviews.form }}     what the profile's form asks (fields.form_schema)
    {{ reviews.summary }}  average, stars and criteria (services.summary)
    {{ reviews.schema }}   aggregateRating and review for the host's own JSON-LD node, or None (services.schema)

    {% keel_reviews_jsonld item "broker" reviews url=page_url %}
                           the whole node as a script tag, for a page that has none of its own
"""

import json

from django import template
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from keel_reviews import fields, services
from keel_reviews.conf import profile as get_profile

register = template.Library()


@register.simple_tag(takes_context=True)
def keel_reviews_thread(context, obj, profile, newest_first=False):
    samples = services.shows_samples(context.get("request"))
    entries, count = services.thread(obj, newest_first=newest_first, samples=samples)
    rules = get_profile(profile)
    numbers = services.summary(entries, rules) if rules else None
    return {"target": services.target_token(obj, profile), "entries": entries, "count": count,
            "samples": any(entry.is_sample for entry in entries), "form": fields.form_schema(rules), "summary": numbers, "schema": services.schema(entries, numbers, rules)}


@register.simple_tag
def keel_reviews_jsonld(obj, profile, reviews, **node):
    """The target's node with its ratings; keyword arguments add or replace properties (url, image, offers)."""
    if not reviews["schema"]:
        return ""
    data = {"@context": "https://schema.org", "@type": get_profile(profile)["schema"], "name": str(obj),
            **node, **reviews["schema"]}
    # A review is a stranger's text: no "<" may reach the page, or it could close the script tag.
    text = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    return format_html('<script type="application/ld+json">{}</script>', mark_safe(text))


@register.simple_tag
def keel_reviews_target(obj, profile):
    return services.target_token(obj, profile)
