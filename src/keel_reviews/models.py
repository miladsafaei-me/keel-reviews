"""A reviewer (one per email address) and an entry (a comment or a review) attached to any model.

An entry hangs off its target through a content type and the target's key kept as text, so integer and UUID keys
both work. The profile names the page type ("news", "broker", "prop_firm", ...) and decides what the entry may carry.
"""

from __future__ import annotations

import io
import uuid

from django.conf import settings
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.core.files.base import ContentFile
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models.functions import Coalesce
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from . import fields
from .conf import profile as get_profile, setting


class Reviewer(models.Model):
    """One person, known by the email address they typed. The address is never shown on the site."""

    email = models.EmailField(unique=True)
    first_name = models.CharField(max_length=60)
    last_name = models.CharField(max_length=60)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    email_verified_at = models.DateTimeField(null=True, blank=True)
    verify_sent_at = models.DateTimeField(null=True, blank=True)
    approved_count = models.PositiveIntegerField(default=0)
    blocked = models.BooleanField(
        default=False, help_text="A blocked reviewer's new entries are stored as spam and never shown.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.first_name} {self.last_name} <{self.email}>"

    @property
    def is_verified(self) -> bool:
        return self.email_verified_at is not None

    @property
    def is_trusted(self) -> bool:
        """Verified, not blocked, and enough approved entries that new ones skip the queue."""
        threshold = setting("trust_after")
        return threshold is not None and self.is_verified and not self.blocked and self.approved_count >= threshold


class Page(models.Model):
    """A page with no model of its own (a static landing), known by its path. Rows are made from the declared
    ``KEEL_REVIEWS["pages"]`` the first time a page asks for its reviews, never from a visitor's input."""

    path = models.CharField(max_length=200, unique=True)
    title = models.CharField(max_length=200)

    class Meta:
        ordering = ["path"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return self.path


class EntryQuerySet(models.QuerySet):
    def with_votes(self):
        """Adds ``helpful_count`` and ``report_count``. Counted from the votes, never stored on the entry: a host that
        renders its pages again when an entry changes must not do so for every vote."""
        def votes(kind):
            rows = EntryVote.objects.filter(entry=models.OuterRef("pk"), kind=kind).order_by().values("entry")
            return Coalesce(models.Subquery(rows.annotate(n=models.Count("pk")).values("n")), 0,
                            output_field=models.IntegerField())

        return self.annotate(helpful_count=votes(EntryVote.HELPFUL), report_count=votes(EntryVote.REPORT))


class Entry(models.Model):
    """One comment or review on one target. Replies point at an approved top-level entry of the same target."""

    PENDING, APPROVED, REJECTED, SPAM = "pending", "approved", "rejected", "spam"
    STATUS_CHOICES = [(PENDING, "Pending"), (APPROVED, "Approved"), (REJECTED, "Rejected"), (SPAM, "Spam")]

    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE, related_name="+")
    object_id = models.CharField(max_length=64)
    target = GenericForeignKey("content_type", "object_id")
    profile = models.CharField(max_length=40)
    reviewer = models.ForeignKey(Reviewer, on_delete=models.CASCADE, related_name="entries")
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.CASCADE, related_name="replies")
    first_name = models.CharField(max_length=60)
    last_name = models.CharField(max_length=60)
    body = models.TextField()
    # What the profile asks beside the text (fields.py). Criteria and answers are stored by key; their labels come
    # from the profile, so a label can change without touching rows. Brokers keep the label they were chosen under.
    rating = models.PositiveSmallIntegerField(
        null=True, blank=True, db_index=True, validators=[MinValueValidator(1), MaxValueValidator(5)])
    scores = models.JSONField(default=dict, blank=True)
    answers = models.JSONField(default=dict, blank=True)
    brokers = models.JSONField(default=list, blank=True)
    broker_other = models.CharField(max_length=60, blank=True)
    deposit = models.CharField(max_length=20, blank=True)
    best_part = models.CharField(max_length=300, blank=True)
    weakest_part = models.CharField(max_length=300, blank=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=PENDING, db_index=True)
    ip_hash = models.CharField(max_length=32, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    proof_verified_at = models.DateTimeField(
        null=True, blank=True, help_text="When staff looked at the author's proof and found it genuine.")
    customer = models.BooleanField(
        default=False, help_text="The author was a customer when the email address was last checked.")
    is_sample = models.BooleanField(
        default=False, help_text="Made for judging the design. Only signed-in staff ever see it on the site.")
    imported_from = models.CharField(
        max_length=120, blank=True, help_text="The old comment this entry was copied from (app.model:pk).")

    objects = EntryQuerySet.as_manager()

    class Meta:
        ordering = ["created_at"]
        verbose_name_plural = "entries"
        indexes = [models.Index(fields=["content_type", "object_id", "status", "created_at"], name="keel_rev_target_idx")]
        constraints = [models.UniqueConstraint(
            fields=["imported_from"], condition=~models.Q(imported_from=""), name="keel_rev_import_once")]

    def __str__(self):
        return f"{self.display_name}: {self.body[:40]}"

    @property
    def display_name(self) -> str:
        """First name and the initial of the last name: "Milad S."."""
        initial = self.last_name.strip()[:1].upper()
        return f"{self.first_name.strip()} {initial}." if initial else self.first_name.strip()

    @property
    def initials(self) -> str:
        return (self.first_name.strip()[:1] + self.last_name.strip()[:1]).upper()

    @property
    def criteria(self) -> list[dict]:
        """The scored criteria: dicts of key, label and score."""
        return fields.criteria_of(self.scores, get_profile(self.profile))

    @property
    def facts(self) -> list[dict]:
        """The answered experience questions: dicts of key, label and value."""
        return fields.facts_of(self.answers, get_profile(self.profile))

    @property
    def trades_with(self) -> list[str]:
        """The names of the brokers the author has accounts with, the typed one last."""
        return [row["label"] for row in self.brokers] + ([self.broker_other] if self.broker_other else [])

    @property
    def deposit_label(self) -> str:
        return dict(fields.deposit_choices()).get(self.deposit, "")

    @property
    def shown_images(self) -> list:
        """The published pictures. ``services`` prefetches them for a thread; proofs are never among them."""
        prefetched = getattr(self, "prefetched_images", None)
        return prefetched if prefetched is not None else list(EntryImage.published.filter(entry=self))


class EntryVote(models.Model):
    """One visitor's "helpful" or "report" on one entry. The visitor is a one-way code of their network address and
    the entry together, so two votes of one person cannot be linked, and no cookie is needed."""

    HELPFUL, REPORT = "helpful", "report"
    KIND_CHOICES = [(HELPFUL, "Helpful"), (REPORT, "Report")]

    entry = models.ForeignKey(Entry, on_delete=models.CASCADE, related_name="votes")
    kind = models.CharField(max_length=7, choices=KIND_CHOICES)
    voter = models.CharField(max_length=32)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["entry", "kind", "voter"], name="keel_rev_one_vote")]

    def __str__(self):
        return f"{self.get_kind_display()} on entry {self.entry_id}"


class OfficialReply(models.Model):
    """An answer staff publish under an entry, in a frame of its own: the editorial desk's, or the reviewed company's
    (which staff paste in after checking who sent it)."""

    EDITOR, COMPANY = "editor", "company"
    KIND_CHOICES = [(EDITOR, _("Editor's reply")), (COMPANY, _("Company's reply"))]

    entry = models.ForeignKey(Entry, on_delete=models.CASCADE, related_name="official_replies")
    kind = models.CharField(max_length=7, choices=KIND_CHOICES, default=EDITOR)
    name = models.CharField(max_length=80, help_text="Who answers, as shown: a desk or the company.")
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_at"]
        verbose_name_plural = "official replies"
        constraints = [models.UniqueConstraint(fields=["entry", "kind"], name="keel_rev_one_official")]

    def __str__(self):
        return f"{self.get_kind_display()} on entry {self.entry_id}"


def _image_path(_instance, filename: str) -> str:
    return f"{setting('image_dir')}/{timezone.now():%Y/%m}/{filename}"


class PublishedImages(models.Manager):
    """Public pictures that are on the site now, without their stored bytes."""

    def get_queryset(self):
        return super().get_queryset().filter(kind=EntryImage.PUBLIC).exclude(file="").defer("data")


class EntryImage(models.Model):
    """One picture of an entry. The bytes live in the database, so nothing an editor has not approved, and no proof
    ever, has an address. Approving the entry writes a public picture and its thumbnail to the media storage;
    moderating the entry away deletes both files again."""

    PUBLIC, PROOF = "public", "proof"
    KIND_CHOICES = [(PUBLIC, "Public"), (PROOF, "Proof, staff only")]
    THUMB_SIDE = 320

    entry = models.ForeignKey(Entry, on_delete=models.CASCADE, related_name="images")
    kind = models.CharField(max_length=6, choices=KIND_CHOICES, default=PUBLIC)
    position = models.PositiveSmallIntegerField(default=0)
    data = models.BinaryField()
    width = models.PositiveIntegerField()
    height = models.PositiveIntegerField()
    file = models.FileField(upload_to=_image_path, blank=True)
    thumb = models.FileField(upload_to=_image_path, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = models.Manager()
    published = PublishedImages()

    class Meta:
        ordering = ["position", "pk"]

    def __str__(self):
        return f"{self.get_kind_display()} picture of entry {self.entry_id}"

    def publish(self) -> None:
        """Write the picture and a square thumbnail to the media storage. A proof never gets there."""
        if self.kind != self.PUBLIC or self.file:
            return
        from PIL import Image, ImageOps

        raw = bytes(self.data)
        thumb = io.BytesIO()
        with Image.open(io.BytesIO(raw)) as picture:
            ImageOps.fit(picture, (self.THUMB_SIDE, self.THUMB_SIDE)).save(thumb, "WEBP", quality=80)
        stem = uuid.uuid4().hex
        self.file.save(f"{stem}.webp", ContentFile(raw), save=False)
        self.thumb.save(f"{stem}-thumb.webp", ContentFile(thumb.getvalue()), save=False)
        self.save(update_fields=["file", "thumb"])

    def delete_files(self) -> None:
        for field in (self.file, self.thumb):
            if field:
                field.delete(save=False)

    def unpublish(self) -> None:
        if self.file or self.thumb:
            self.delete_files()
            self.save(update_fields=["file", "thumb"])


@receiver(post_delete, sender=EntryImage, dispatch_uid="keel_reviews.image_files")
def _delete_image_files(instance, **_kwargs):
    instance.delete_files()
