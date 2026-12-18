"""A reviewer (one per email address) and an entry (a comment or a review) attached to any model.

An entry hangs off its target through a content type and the target's key kept as text, so integer and UUID keys
both work. The profile names the page type ("news", "broker", "prop_firm", ...) and decides what the entry may carry.
"""

from __future__ import annotations

from django.conf import settings
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models

from .conf import setting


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
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=PENDING, db_index=True)
    ip_hash = models.CharField(max_length=32, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at"]
        verbose_name_plural = "entries"
        indexes = [models.Index(fields=["content_type", "object_id", "status", "created_at"], name="keel_rev_target_idx")]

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
