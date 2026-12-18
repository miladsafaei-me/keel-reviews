"""Template tags for the host's own comment markup.

    {% load keel_reviews %}
    {% keel_reviews_thread post "news" as reviews %}
    {{ reviews.target }}   the signed token the form and the list endpoint carry
    {{ reviews.entries }}  approved top-level entries, each with .approved_replies
    {{ reviews.count }}    every approved entry, replies included
"""

from django import template

from keel_reviews import services

register = template.Library()


@register.simple_tag
def keel_reviews_thread(obj, profile, newest_first=False):
    entries, count = services.thread(obj, newest_first=newest_first)
    return {"target": services.target_token(obj, profile), "entries": entries, "count": count}


@register.simple_tag
def keel_reviews_target(obj, profile):
    return services.target_token(obj, profile)
