"""What a profile adds to a comment: stars, criteria, experience questions, brokers, a deposit band, the best and
weakest part, and pictures. One module reads a profile three ways: the schema a form is drawn from, the check of a
submission, and the labels a card shows.

POST names: ``rating``, ``score_<criterion>``, ``q_<question>``, ``brokers`` (repeated), ``broker_other``,
``deposit``, ``best_part``, ``weakest_part``, ``images`` and ``proofs`` (files).
"""

from __future__ import annotations

from collections.abc import Mapping

from django.utils.module_loading import import_string
from django.utils.translation import gettext as _

from .conf import setting

STARS = range(1, 6)
# The Pillow decoders a visitor's file may reach; a phone's MPO opens through the JPEG one.
IMAGE_FORMATS = ("JPEG", "PNG", "WEBP")
IMAGE_ACCEPT = "image/jpeg,image/png,image/webp"


def _yes_no():
    return [("yes", _("Yes")), ("no", _("No"))]


def question_choices(question: Mapping) -> list[tuple[str, str]]:
    """The choices of a "choice" or "yes_no" question as (key, label)."""
    if question["type"] == "yes_no":
        return _yes_no()
    return [(str(key), str(label)) for key, label in question.get("choices", [])]


def broker_choices() -> list[tuple[str, str]]:
    """The host's broker list as (key, label): ``KEEL_REVIEWS["brokers"]``, a list or a callable (or its path)."""
    source = setting("brokers")
    if isinstance(source, str):
        source = import_string(source)
    if callable(source):
        source = source()
    return [(str(key), str(label)) for key, label in source or []]


def deposit_choices() -> list[tuple[str, str]]:
    return [(str(key), str(label)) for key, label in setting("deposit_bands")]


def form_schema(profile: Mapping) -> dict:
    """Everything the host needs to draw the form of one profile, with the POST name of every field."""
    images = profile["images"]
    return {
        "rating": profile["rating"],
        "stars": list(STARS),
        "criteria": [{"key": key, "name": f"score_{key}", "label": str(label)} for key, label in profile["criteria"]],
        "questions": [
            {
                "key": question["key"],
                "name": f"q_{question['key']}",
                "label": str(question["label"]),
                "type": question["type"],
                "required": bool(question.get("required")),
                "choices": question_choices(question),
                "min": question.get("min", 0),
                "max": question.get("max", 1_000_000),
                "when_name": f"q_{question['when'][0]}" if question.get("when") else "",
                "when_value": question["when"][1] if question.get("when") else "",
            }
            for question in profile["questions"]
        ],
        "brokers": broker_choices() if profile["brokers"] else [],
        "broker_other": bool(profile["brokers"]),
        "deposit": deposit_choices() if profile["deposit"] else [],
        "best_weakest": profile["best_weakest"],
        "part_max": setting("part_max"),
        "images": {
            "max": images,
            "max_mb": setting("image_max_mb"),
            "accept": IMAGE_ACCEPT,
            "proofs": bool(images and profile["proofs"]),
        } if images else None,
    }


def _star(raw: str) -> int | None:
    return int(raw) if raw in {str(star) for star in STARS} else None


def _answers(data, profile: Mapping, errors: dict) -> dict:
    """The valid answers, key to value. A question whose ``when`` does not hold is dropped, not refused."""
    answers: dict = {}
    for question in profile["questions"]:
        key, name = question["key"], f"q_{question['key']}"
        when = question.get("when")
        if when and answers.get(when[0]) != when[1]:
            continue
        raw = str(data.get(name, "")).strip()
        if not raw:
            if question.get("required"):
                errors[name] = _("Answer this question.")
            continue
        if question["type"] == "number":
            low, high = question.get("min", 0), question.get("max", 1_000_000)
            # isdecimal also takes other scripts' digits, which int() reads; the length cap keeps int() cheap.
            if len(raw) <= 9 and raw.isdecimal() and low <= int(raw) <= high:
                answers[key] = int(raw)
            else:
                errors[name] = _("Enter a number from {low} to {high}.").format(low=low, high=high)
        elif raw in dict(question_choices(question)):
            answers[key] = raw
        else:
            errors[name] = _("Choose one of the options.")
    return answers


def _uploads(files, profile: Mapping, errors: dict) -> list[tuple[str, object]]:
    """The files as (kind, file), after the checks that need no decoding: how many, and how big."""
    limit = profile["images"]
    if not limit:
        return []
    uploads = [("public", file) for file in files.getlist("images")]
    if profile["proofs"]:
        uploads += [("proof", file) for file in files.getlist("proofs")]
    if len(uploads) > limit:
        errors["images"] = _("Add up to {count} pictures.").format(count=limit)
        return []
    for kind, file in uploads:
        if file.size > setting("image_max_mb") * 1024 * 1024:
            errors["images" if kind == "public" else "proofs"] = _(
                "Each picture can be up to {size} MB.").format(size=setting("image_max_mb"))
    return uploads


def parse(data, files, profile: Mapping) -> tuple[dict, list, dict]:
    """(entry field values, uploads, errors by POST name) of a top-level submission. Fields the profile does not
    declare are ignored, so a forged one never reaches the database."""
    errors: dict = {}
    values: dict = {}

    if profile["rating"]:
        raw = str(data.get("rating", "")).strip()
        values["rating"] = _star(raw)
        if values["rating"] is None and (raw or profile["rating"] == "required"):
            errors["rating"] = _("Choose from 1 to 5 stars.")

    scores = {}
    for key, _label in profile["criteria"]:
        raw = str(data.get(f"score_{key}", "")).strip()
        if raw:
            scores[key] = _star(raw)
            if scores[key] is None:
                errors[f"score_{key}"] = _("Choose from 1 to 5 stars.")
    values["scores"] = scores
    values["answers"] = _answers(data, profile, errors)

    if profile["brokers"]:
        labels = dict(broker_choices())
        chosen = list(dict.fromkeys(data.getlist("brokers")))
        if any(key not in labels for key in chosen):
            errors["brokers"] = _("Choose from the list.")
        else:
            values["brokers"] = [{"key": key, "label": labels[key]} for key in chosen]
        values["broker_other"] = " ".join(str(data.get("broker_other", "")).split())[:60]

    if profile["deposit"]:
        raw = str(data.get("deposit", "")).strip()
        if raw and raw not in dict(deposit_choices()):
            errors["deposit"] = _("Choose one of the options.")
        values["deposit"] = raw

    if profile["best_weakest"]:
        for name in ("best_part", "weakest_part"):
            values[name] = " ".join(str(data.get(name, "")).split())
            if len(values[name]) > setting("part_max"):
                errors[name] = _("Keep this under {count} characters.").format(count=setting("part_max"))

    return values, _uploads(files, profile, errors), errors


def encode(uploads: list) -> tuple[list[dict], dict]:
    """Decode every upload to an upright WebP without metadata: (EntryImage field values, errors). Costs real work,
    so it runs only after the anti-spam gate."""
    from keel_web.admin_shell.image_upload import encode_webp

    encoded, errors = [], {}
    for position, (kind, file) in enumerate(uploads):
        try:
            data, width, height = encode_webp(
                file.read(), max_bytes=setting("image_max_mb") * 1024 * 1024, max_side=setting("image_max_side"),
                max_pixels=setting("image_max_pixels"), formats=IMAGE_FORMATS, quality=82,
            )
        except ValueError:
            errors["images" if kind == "public" else "proofs"] = _(
                "{name} could not be read. Use a JPEG, PNG or WebP picture.").format(name=file.name[:60])
            continue
        encoded.append({"kind": kind, "position": position, "data": data, "width": width, "height": height})
    return encoded, errors


def criteria_of(scores: Mapping, profile: Mapping | None) -> list[dict]:
    """The scored criteria in the profile's order, as label and score. A criterion the host dropped is left out."""
    return [
        {"key": key, "label": str(label), "score": scores[key]}
        for key, label in (profile or {}).get("criteria", []) if key in scores
    ]


def facts_of(answers: Mapping, profile: Mapping | None) -> list[dict]:
    """The answered questions in the profile's order, as label and shown value."""
    facts = []
    for question in (profile or {}).get("questions", []):
        if question["key"] not in answers:
            continue
        value = answers[question["key"]]
        if question["type"] != "number":
            value = dict(question_choices(question)).get(value)
            if value is None:
                continue
        facts.append({"key": question["key"], "label": str(question["label"]), "value": str(value)})
    return facts
