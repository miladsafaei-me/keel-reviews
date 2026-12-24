"""Sample reviews for judging the design of a live page. Only signed-in staff see them (services.shows_samples).

    manage.py keel_reviews_samples samples.json     load a file ("-" reads standard input), replacing earlier samples
    manage.py keel_reviews_samples --clear          delete every sample, its reviewer and its pictures

The file is a list. Each row names its page, ``"page": "/tool"`` for a declared page or ``"model": "blog.post"``,
``"slug"`` and ``"profile"`` for a model's row, and carries ``first_name``, ``last_name``, ``body`` and any of
``rating``, ``scores``, ``answers``, ``brokers`` (keys), ``broker_other``, ``best_part``, ``weakest_part``,
``days_ago``, ``verified``, ``customer``, ``helpful`` (a count), ``pictures`` (base64), ``official`` (``kind``,
``name``, ``body``) and ``replies`` (``first_name``, ``last_name``, ``body``, ``days_ago``). It is checked like a
visitor's form, and nothing is written when a row fails.
"""

import base64
import json
import sys
from datetime import timedelta
from pathlib import Path

from django.apps import apps
from django.contrib.contenttypes.models import ContentType
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.http import QueryDict
from django.utils import timezone
from django.utils.datastructures import MultiValueDict

from keel_reviews import fields, services
from keel_reviews.conf import profile as get_profile
from keel_reviews.models import Entry, EntryImage, EntryVote, OfficialReply, Reviewer

# A reserved domain: no mail can ever leave for it.
DOMAIN = "sample.invalid"


def clear() -> int:
    # One by one through the images, so their files leave the media storage with them.
    for image in EntryImage.objects.filter(entry__is_sample=True):
        image.delete()
    count = Entry.objects.filter(is_sample=True).count()
    Entry.objects.filter(is_sample=True).delete()
    Reviewer.objects.filter(email__endswith=f"@{DOMAIN}", entries__isnull=True).delete()
    return count


def _target(row):
    """(content type, object id, profile name, profile) of the page a row names."""
    if "page" in row:
        return services.page_target(row["page"])
    model = apps.get_model(row["model"])
    target = model._default_manager.get(slug=row["slug"])
    return ContentType.objects.get_for_model(model), str(target.pk), row["profile"], get_profile(row["profile"])


def _checked(row, profile) -> tuple[dict, list]:
    data = QueryDict(mutable=True)
    data["rating"] = row.get("rating") or ""
    for key, value in row.get("scores", {}).items():
        data[f"score_{key}"] = value
    for key, value in row.get("answers", {}).items():
        data[f"q_{key}"] = value
    data.setlist("brokers", row.get("brokers", []))
    for name in ("broker_other", "deposit", "best_part", "weakest_part"):
        data[name] = row.get(name, "")
    files = MultiValueDict({"images": [
        SimpleUploadedFile(f"{place}.webp", base64.b64decode(raw)) for place, raw in enumerate(row.get("pictures", []))]})
    values, uploads, errors = fields.parse(data, files, profile)
    unknown = set(row.get("scores", {})) - {key for key, _label in profile["criteria"]}
    unknown |= set(row.get("answers", {})) - {question["key"] for question in profile["questions"]}
    images, image_errors = fields.encode(uploads)
    if errors or image_errors or unknown:
        raise ValueError({**errors, **image_errors, **({"unknown": sorted(unknown)} if unknown else {})})
    return values, images


class Command(BaseCommand):
    help = "Load or clear the sample reviews only signed-in staff see."

    def add_arguments(self, parser):
        parser.add_argument("file", nargs="?")
        parser.add_argument("--clear", action="store_true")

    def _write(self, number, row, profile_name, target, *, parent=None, values=None):
        reviewer, _created = Reviewer.objects.get_or_create(
            email=f"{number}@{DOMAIN}", defaults={"first_name": row["first_name"], "last_name": row["last_name"]})
        when = timezone.now() - timedelta(days=row.get("days_ago", 0), minutes=(number * 97) % 1300)
        Reviewer.objects.filter(pk=reviewer.pk).update(email_verified_at=when if row.get("verified") else None)
        entry = Entry.objects.create(
            content_type=target[0], object_id=target[1], profile=profile_name, reviewer=reviewer, parent=parent,
            first_name=row["first_name"], last_name=row["last_name"], body=row["body"], status=Entry.APPROVED,
            is_sample=True, approved_at=when, customer=bool(row.get("customer")), **(values or {}))
        Entry.objects.filter(pk=entry.pk).update(created_at=when, updated_at=when)
        return entry, when

    def handle(self, *args, **options):
        if options["clear"]:
            self.stdout.write(f"{clear()} sample entries deleted.")
            return
        if not options["file"]:
            raise CommandError("Name a file, - for standard input, or --clear.")
        rows = json.loads(sys.stdin.read() if options["file"] == "-" else Path(options["file"]).read_text())
        ready, problems = [], []
        for place, row in enumerate(rows):
            try:
                target = _target(row)
                ready.append((row, target, *_checked(row, target[3])))
            except Exception as exc:  # noqa: BLE001 - every bad row is named before anything is written
                problems.append(f"row {place} ({row.get('page') or row.get('slug')}): {type(exc).__name__} {exc}")
        if problems:
            raise CommandError("Nothing written.\n" + "\n".join(problems[:20]))
        number, saved = 0, []
        with transaction.atomic():
            clear()
            for row, target, values, images in ready:
                number += 1
                entry, when = self._write(number, row, target[2], target, values=values)
                EntryVote.objects.bulk_create(
                    EntryVote(entry=entry, kind=EntryVote.HELPFUL, voter=f"sample-{vote}")
                    for vote in range(row.get("helpful", 0)))
                if row.get("official"):
                    answer = OfficialReply.objects.create(entry=entry, **row["official"])
                    OfficialReply.objects.filter(pk=answer.pk).update(created_at=min(when + timedelta(days=1), timezone.now()))
                saved += [EntryImage.objects.create(entry=entry, **image) for image in images]
                for reply in row.get("replies", []):
                    number += 1
                    self._write(number, reply, target[2], target, parent=entry)
        for image in saved:
            image.publish()
        pages = len({(target[0].pk, target[1]) for _row, target, _values, _images in ready})
        self.stdout.write(f"{len(ready)} sample reviews on {pages} pages, {len(saved)} pictures. Only staff see them.")
