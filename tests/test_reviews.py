from django.contrib.contenttypes.models import ContentType
from django.core import mail
from django.core.cache import cache
from django.template import Context, Template
from unittest import mock

from django.test import TestCase, override_settings

from keel_web import antispam

from keel_reviews import services
from keel_reviews.models import Entry, Reviewer

from .models import Article, Other


def answer(captcha):
    return captcha["a"] + captcha["b"] if captcha["op"] == "+" else captcha["a"] - captcha["b"]


class SubmitCase(TestCase):
    def setUp(self):
        cache.clear()
        dns = mock.patch("keel_web.antispam.domain_accepts_mail", return_value=True)
        dns.start()
        self.addCleanup(dns.stop)
        self.article = Article.objects.create(title="Payout rules change")
        self.target = services.target_token(self.article, "news")

    def post(self, **overrides):
        bundle = antispam.issue()
        data = {
            "target": self.target, "first_name": "Milad", "last_name": "Safaei", "email": "reader@example.com",
            "body": "Useful piece.", "website": "", "form_token": bundle["form_token"], "elapsed": "4000",
            "captcha": str(answer(bundle["captcha"])), "captcha_token": bundle["captcha"]["token"],
        }
        data.update(overrides)
        return self.client.post("/api/reviews/submit", data)


class ReviewsTest(SubmitCase):
    def test_target_token_refuses_a_model_outside_the_profile(self):
        with self.assertRaises(services.BadTarget):
            services.target_token(Other.objects.create(title="x"), "news")
        with self.assertRaises(services.BadTarget):
            services.target_token(self.article, "missing")

    def test_tampered_target_is_refused(self):
        response = self.post(target=self.target.replace("news", "flat"))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Entry.objects.count(), 0)

    def test_first_entry_waits_and_sends_one_verification_link(self):
        response = self.post()
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["status"], "pending")
        self.assertIn("X-Robots-Tag", response)
        entry = Entry.objects.get()
        self.assertEqual(entry.status, Entry.PENDING)
        self.assertEqual(entry.display_name, "Milad S.")
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("/reviews/verify/", mail.outbox[0].body)
        self.post(body="Second note.")
        self.assertEqual(len(mail.outbox), 1, "a second link inside the resend gap is not sent")

    def test_missing_fields_are_named(self):
        response = self.post(first_name="", last_name="", email="nope", body="")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(set(response.json()["errors"]), {"first_name", "last_name", "email", "body"})

    def test_antispam_gate_runs(self):
        response = self.post(captcha="99")
        self.assertEqual(response.status_code, 400)
        self.assertIn("captcha", response.json()["errors"])
        self.assertEqual(self.post(website="http://spam").status_code, 400)
        self.assertEqual(Entry.objects.count(), 0)

    def test_verification_link_marks_the_reviewer(self):
        self.post()
        reviewer = Reviewer.objects.get()
        response = self.client.get(f"/reviews/verify/{services.verify_token(reviewer)}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["X-Robots-Tag"], "noindex, nofollow")
        reviewer.refresh_from_db()
        self.assertTrue(reviewer.is_verified)
        self.assertEqual(self.client.get("/reviews/verify/bad-token").status_code, 400)

    def test_verified_reviewer_with_two_approved_skips_the_queue(self):
        self.post()
        self.post(body="Another one.")
        reviewer = Reviewer.objects.get()
        services.moderate(Entry.objects.all(), Entry.APPROVED)
        reviewer.refresh_from_db()
        self.assertEqual(reviewer.approved_count, 2)
        self.assertFalse(reviewer.is_trusted, "an unverified email is never trusted")
        services.verify(services.verify_token(reviewer))
        response = self.post(body="Third.")
        self.assertEqual(response.json()["status"], "approved")
        reviewer.refresh_from_db()
        self.assertEqual(reviewer.approved_count, 3)

    def test_blocked_reviewer_goes_to_spam_silently(self):
        Reviewer.objects.create(email="reader@example.com", first_name="M", last_name="S", blocked=True)
        response = self.post()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Entry.objects.get().status, Entry.SPAM)
        self.assertEqual(len(mail.outbox), 0)

    def test_reply_needs_an_approved_top_level_parent(self):
        self.post()
        parent = Entry.objects.get()
        self.assertEqual(self.post(parent=str(parent.pk), email="b@example.com").status_code, 400)
        services.moderate(Entry.objects.filter(pk=parent.pk), Entry.APPROVED)
        self.assertEqual(self.post(parent=str(parent.pk), email="b@example.com").status_code, 200)
        reply = Entry.objects.exclude(pk=parent.pk).get()
        self.assertEqual(reply.parent_id, parent.pk)
        flat = services.target_token(self.article, "flat")
        self.assertEqual(self.post(target=flat, parent=str(parent.pk), email="c@example.com").status_code, 400)

    def test_list_returns_approved_entries_without_emails(self):
        self.post()
        self.post(email="b@example.com", body="Pending one.")
        services.moderate(Entry.objects.filter(body="Useful piece."), Entry.APPROVED)
        response = self.client.get("/api/reviews/list", {"target": self.target, "form": "1"})
        payload = response.json()
        self.assertEqual(payload["count"], 1)
        self.assertEqual(payload["entries"][0]["name"], "Milad S.")
        self.assertNotIn("reader@example.com", response.content.decode())
        self.assertIn("form_token", payload["antispam"])
        self.assertIn("no-cache", response["Cache-Control"])
        self.assertEqual(self.client.get("/api/reviews/list", {"target": "x"}).status_code, 400)

    def test_template_tag_gives_the_thread_and_target(self):
        self.post()
        services.moderate(Entry.objects.all(), Entry.APPROVED)
        html = Template(
            '{% load keel_reviews %}{% keel_reviews_thread article "news" as r %}{{ r.count }}|{{ r.entries.0.display_name }}|{{ r.target }}'
        ).render(Context({"article": self.article}))
        count, name, token = html.split("|", 2)
        self.assertEqual((count, name), ("1", "Milad S."))
        ct, object_id, profile, _p = services.resolve_target(token.replace("&amp;", "&"))
        self.assertEqual((ct, object_id, profile), (ContentType.objects.get_for_model(Article), str(self.article.pk), "news"))

    def test_moderating_away_lowers_the_count(self):
        self.post()
        services.moderate(Entry.objects.all(), Entry.APPROVED)
        services.moderate(Entry.objects.all(), Entry.REJECTED)
        self.assertEqual(Reviewer.objects.get().approved_count, 0)

    @override_settings(KEEL_REVIEWS={"profiles": {"news": {"targets": ["tests.article"]}}, "trust_after": None})
    def test_trust_off_keeps_everything_in_the_queue(self):
        reviewer = Reviewer.objects.create(email="reader@example.com", first_name="M", last_name="S",
                                           approved_count=50)
        services.verify(services.verify_token(reviewer))
        self.assertEqual(self.post().json()["status"], "pending")
