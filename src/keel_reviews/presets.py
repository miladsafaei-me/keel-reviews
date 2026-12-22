"""Ready profiles for the page types the financial sites share. A host adds its models and changes what differs::

    from keel_reviews import presets

    KEEL_REVIEWS = {
        "profiles": {
            "prop_firm": {**presets.PROP_FIRM, "targets": ["firms.firm"]},
            "broker": {**presets.BROKER, "targets": ["brokers.broker"]},
        },
        "brokers": "mysite.brokers.review_choices",
    }

Keys (of criteria, questions and choices) are stored with each entry, so never rename one that is live; labels are
free to change. Labels are lazy, so importing this module from settings.py is safe.
"""

from django.utils.translation import gettext_lazy as _

NEWS = {"rating": "optional", "images": 3}

BROKER = {
    "rating": "required",
    "criteria": [
        ("platform", _("Platform")),
        ("withdrawals", _("Withdrawals")),
        ("support", _("Support")),
        ("fees", _("Fees")),
    ],
    "questions": [
        {"key": "time_with_broker", "label": _("Time with this broker"), "type": "choice", "choices": [
            ("under_1m", _("Under a month")), ("1_6m", _("1 to 6 months")), ("6_12m", _("6 to 12 months")),
            ("1_3y", _("1 to 3 years")), ("over_3y", _("Over 3 years"))]},
        {"key": "withdrawal", "label": _("Successful withdrawal"), "type": "yes_no"},
    ],
    "brokers": True,
    "deposit": True,
    "best_weakest": True,
    "images": 3,
    "proofs": True,
    "schema": "Organization",
}

PROP_FIRM = {
    "rating": "required",
    "criteria": [
        ("rules", _("Rules")),
        ("payout", _("Payout")),
        ("support", _("Support")),
        ("conditions", _("Trading conditions")),
    ],
    "questions": [
        {"key": "account_size", "label": _("Account size"), "type": "choice", "choices": [
            ("under_10k", _("Under $10K")), ("10k", "$10K"), ("25k", "$25K"), ("50k", "$50K"), ("100k", "$100K"),
            ("150k", "$150K"), ("200k", "$200K"), ("over_200k", _("Over $200K"))]},
        {"key": "program", "label": _("Program"), "type": "choice", "choices": [
            ("1_step", _("1 step")), ("2_step", _("2 steps")), ("3_step", _("3 steps")),
            ("instant", _("Instant funding"))]},
        {"key": "payout", "label": _("Received a payout"), "type": "yes_no"},
        {"key": "payout_count", "label": _("Number of payouts"), "type": "number", "min": 1, "max": 500,
         "when": ("payout", "yes")},
        {"key": "funding_period", "label": _("Time funded"), "type": "choice", "choices": [
            ("not_funded", _("Not funded yet")), ("under_1m", _("Under a month")), ("1_3m", _("1 to 3 months")),
            ("3_6m", _("3 to 6 months")), ("6_12m", _("6 to 12 months")), ("over_1y", _("Over a year"))]},
    ],
    "brokers": True,
    "best_weakest": True,
    "images": 3,
    "proofs": True,
    "schema": "Organization",
}

PRODUCT = {
    "rating": "required",
    "criteria": [
        ("performance", _("Performance")),
        ("ease", _("Ease of use")),
        ("support", _("Support")),
    ],
    "questions": [
        {"key": "time_used", "label": _("Time used"), "type": "choice", "choices": [
            ("under_1w", _("Under a week")), ("1w_1m", _("1 week to 1 month")), ("1_6m", _("1 to 6 months")),
            ("over_6m", _("Over 6 months"))]},
        {"key": "plan", "label": _("Plan"), "type": "choice", "choices": [
            ("free", _("Free")), ("trial", _("Trial")), ("paid", _("Paid"))]},
    ],
    "best_weakest": True,
    "images": 3,
    "schema": "SoftwareApplication",
}
