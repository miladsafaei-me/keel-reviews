"""Copy a site's old post comments into keel-reviews entries.

    python manage.py keel_reviews_import                 what it would copy; writes nothing
    python manage.py keel_reviews_import --apply         copy

Reads keel-cms's Comment and NewsComment, or any model of the same shape: ``--source blog.comment:post`` names the
model and its field that points at the commented object. The old rows are never changed. A second run copies only what
is new, so it can run once before a switch and once after it. Deeper replies move under their top-level comment,
because an entry has one level of replies.
"""

from __future__ import annotations

from collections import Counter

from django.apps import apps
from django.contrib.contenttypes.models import ContentType
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from keel_reviews.conf import profile as get_profile
from keel_reviews.models import Entry, Reviewer
from keel_reviews.services import recount

KEEL_CMS = ("keel_cms.comment:post", "keel_cms.newscomment:news_post")


class Command(BaseCommand):
    help = "Copy old post comments (keel-cms or the same shape) into keel-reviews. Writes nothing without --apply."

    def add_arguments(self, parser):
        parser.add_argument("--source", action="append", metavar="APP.MODEL:FIELD",
                            help="A comment model and its target field. Default: keel-cms's two comment models.")
        parser.add_argument("--profile", default="news", help="The profile the entries get. Default: news.")
        parser.add_argument("--apply", action="store_true", help="Write the entries.")

    def handle(self, *args, source=None, profile="news", apply=False, **options):
        rules = get_profile(profile)
        if rules is None:
            raise CommandError(f"No KEEL_REVIEWS profile named {profile!r}.")
        reviewers = set()
        with transaction.atomic():
            for spec in source or KEEL_CMS:
                counts = self._copy(spec, profile, rules, apply, reviewers)
                self.stdout.write(f"{spec}: " + (", ".join(f"{n} {key}" for key, n in sorted(counts.items())) or "nothing"))
            recount(reviewers)
        self.stdout.write("Copied." if apply else "Dry run, nothing written. Add --apply to copy.")

    def _copy(self, spec, profile, rules, apply, reviewers) -> Counter:
        label, _, field = spec.partition(":")
        try:
            model = apps.get_model(label)
            target_model = model._meta.get_field(field).related_model
        except (LookupError, ValueError) as exc:
            raise CommandError(f"--source {spec}: {exc}")
        if target_model._meta.label_lower not in rules["targets"]:
            raise CommandError(f"Profile {profile!r} does not take {target_model._meta.label_lower}.")
        content_type = ContentType.objects.get_for_model(target_model)
        rows = {row.pk: row for row in model._base_manager.select_related("user").order_by("created_at")}
        ref = lambda pk: f"{model._meta.label_lower}:{pk}"  # noqa: E731
        done = dict(Entry.objects.filter(imported_from__startswith=ref("")).values_list("imported_from", "pk"))
        counts: Counter = Counter()

        def root_of(row):
            seen = {row.pk}
            while row.parent_id and row.parent_id in rows and row.parent_id not in seen:
                row = rows[row.parent_id]
                seen.add(row.pk)
            return row

        # Top-level comments first: a reply needs its parent's entry.
        for row in sorted(rows.values(), key=lambda row: root_of(row).pk != row.pk):
            if ref(row.pk) in done:
                counts["already copied"] += 1
                continue
            counts[row.status] += 1
            if not apply:
                continue
            root = root_of(row)
            first, last = self._name(row)
            reviewer, _created = Reviewer.objects.get_or_create(
                email=self._email(row, ref(row.pk)), defaults={"first_name": first, "last_name": last, "user": row.user})
            entry = Entry.objects.create(
                content_type=content_type, object_id=str(getattr(row, f"{field}_id")), profile=profile,
                reviewer=reviewer, parent_id=done[ref(root.pk)] if root.pk != row.pk else None,
                first_name=first, last_name=last, body=row.body, status=row.status, imported_from=ref(row.pk),
                approved_at=row.created_at if row.status == Entry.APPROVED else None,
            )
            # auto_now_add wrote today; the comment keeps its own date.
            Entry.objects.filter(pk=entry.pk).update(created_at=row.created_at)
            done[ref(row.pk)] = entry.pk
            reviewers.add(reviewer.pk)
        return counts

    @staticmethod
    def _name(row) -> tuple[str, str]:
        name = row.author_name or (row.user and (row.user.get_full_name() or row.user.get_username())) or "Guest"
        first, _, last = " ".join(name.split()).partition(" ")
        return first[:60], last[:60]

    @staticmethod
    def _email(row, ref) -> str:
        """The author's address, or one on the reserved .invalid domain that no mail can ever reach."""
        email = row.author_email or (row.user and row.user.email) or ""
        return email.strip().lower() or f"{ref.replace(':', '-')}@import.invalid"
