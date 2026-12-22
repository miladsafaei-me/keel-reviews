"""Stars, criteria, questions, brokers, deposit, best and weakest part, and pictures (fields.py, EntryImage)."""
import io
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.template import Context, Template
from PIL import Image

from keel_reviews import fields, services
from keel_reviews.conf import profile
from keel_reviews.models import Entry, EntryImage, Reviewer

from .test_reviews import SubmitCase


def picture(name="shot.jpg", size=(2400, 1200), color="#0a6"):
    buf = io.BytesIO()
    exif = Image.Exif()
    exif[0x010F] = "SecretPhone"
    Image.new("RGB", size, color).save(buf, "JPEG", exif=exif)
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/jpeg")


def media_files():
    return [path for path in Path(settings.MEDIA_ROOT).rglob("*.webp")]


class RatingsTest(SubmitCase):
    def review(self, profile_name="prop_firm", **data):
        return self.post(target=services.target_token(self.article, profile_name), **{"rating": "5", **data})

    def approve(self):
        services.moderate(Entry.objects.all(), Entry.APPROVED)

    def trusted(self):
        reviewer = Reviewer.objects.create(email="reader@example.com", first_name="M", last_name="S",
                                           approved_count=5)
        services.verify(services.verify_token(reviewer))

    def test_full_prop_firm_review_is_stored_and_listed(self):
        response = self.review(
            score_rules="4", score_payout="5", q_account_size="50k", q_program="2_step", q_payout="yes",
            q_payout_count="2", brokers=["beta", "alpha"], broker_other=" Delta  One ", best_part="Fast payouts",
            weakest_part="High fees")
        self.assertEqual(response.status_code, 200, response.content)
        entry = Entry.objects.get()
        self.assertEqual((entry.rating, entry.scores), (5, {"rules": 4, "payout": 5}))
        self.assertEqual(entry.answers, {"account_size": "50k", "program": "2_step", "payout": "yes",
                                         "payout_count": 2})
        self.assertEqual(entry.trades_with, ["Beta Trade", "Alpha Markets", "Delta One"])
        self.approve()
        row = self.client.get("/api/reviews/list", {"target": services.target_token(self.article, "prop_firm")}
                              ).json()["entries"][0]
        self.assertEqual(row["rating"], 5)
        self.assertEqual([c["label"] for c in row["criteria"]], ["Rules", "Payout"])
        self.assertEqual([f["value"] for f in row["facts"]], ["$50K", "2 steps", "Yes", "2"])
        self.assertEqual((row["best_part"], row["weakest_part"]), ("Fast payouts", "High fees"))

    def test_required_optional_and_absent_stars(self):
        self.assertIn("rating", self.review(rating="").json()["errors"])
        for bad in ("0", "6", "4.5", "x", "٥"):
            self.assertIn("rating", self.review("story", rating=bad).json()["errors"], bad)
        self.assertEqual(self.review("story", rating="").status_code, 200)
        self.assertIsNone(Entry.objects.get().rating)
        self.assertEqual(self.review("news", rating="5", best_part="x", deposit="1k_10k").status_code, 200)
        forged = Entry.objects.get(profile="news")
        self.assertEqual((forged.rating, forged.best_part, forged.deposit), (None, "", ""))

    def test_values_outside_the_profile_are_refused(self):
        errors = self.review("broker", score_fees="9", q_time_with_broker="ages", brokers=["nope"], deposit="lots",
                             best_part="x" * 161).json()["errors"]
        self.assertEqual(set(errors), {"score_fees", "q_time_with_broker", "brokers", "deposit", "best_part"})
        for count in ("0", "501", "-1", "2.5", "9" * 5000):
            self.assertIn("q_payout_count", self.review(q_payout="yes", q_payout_count=count).json()["errors"])
        self.assertEqual(Entry.objects.count(), 0)

    def test_a_question_whose_condition_fails_is_dropped(self):
        self.assertEqual(self.review(q_payout="no", q_payout_count="7").status_code, 200)
        self.assertEqual(Entry.objects.get().answers, {"payout": "no"})

    def test_deposit_shows_its_band(self):
        self.assertEqual(self.review("broker", deposit="1k_10k").status_code, 200)
        self.assertEqual(Entry.objects.get().deposit_label, "$1k to $10k")

    def test_reply_carries_text_only_and_needs_no_stars(self):
        self.review()
        self.approve()
        parent = Entry.objects.get()
        response = self.review(parent=str(parent.pk), rating="1", email="b@example.com", images=[picture()])
        self.assertEqual(response.status_code, 200, response.content)
        reply = Entry.objects.get(parent=parent)
        self.assertIsNone(reply.rating)
        self.assertEqual(EntryImage.objects.count(), 0)

    def test_pictures_have_no_file_until_approved_and_lose_it_when_moderated_away(self):
        before = set(media_files())
        response = self.review(images=[picture(), picture("b.jpg")], proofs=[picture("payout.jpg")])
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(EntryImage.objects.count(), 3)
        image = EntryImage.objects.filter(kind="public").first()
        self.assertEqual((image.width, image.height), (1600, 800))
        self.assertNotIn(b"SecretPhone", bytes(image.data))
        self.assertEqual(set(media_files()), before)
        self.approve()
        self.assertEqual(len(set(media_files()) - before), 4, "two pictures with a thumbnail each, no proof")
        payload = self.client.get("/api/reviews/list", {"target": services.target_token(self.article, "prop_firm")})
        images = payload.json()["entries"][0]["images"]
        self.assertEqual(len(images), 2)
        self.assertTrue(images[0]["url"].startswith("/media/reviews/"))
        self.assertNotIn("proof", payload.content.decode().replace("proof_verified", ""))
        self.approve()
        self.assertEqual(len(set(media_files()) - before), 4, "approving twice writes nothing new")
        services.moderate(Entry.objects.all(), Entry.REJECTED)
        self.assertEqual(set(media_files()), before)
        self.assertEqual(EntryImage.published.count(), 0)
        self.approve()
        Entry.objects.all().delete()
        self.assertEqual(set(media_files()), before, "deleting an entry deletes its files")

    def test_picture_limits(self):
        four = self.review(images=[picture() for _ in range(2)], proofs=[picture() for _ in range(2)])
        self.assertIn("images", four.json()["errors"])
        fake = SimpleUploadedFile("x.png", b"<svg onload=alert(1)>", content_type="image/png")
        self.assertIn("images", self.review(images=[fake]).json()["errors"])
        big = SimpleUploadedFile("big.jpg", b"0" * (5 * 1024 * 1024 + 1), content_type="image/jpeg")
        self.assertIn("proofs", self.review(proofs=[big]).json()["errors"])
        self.assertEqual(self.review("product", proofs=[picture()]).status_code, 200)
        self.assertEqual(EntryImage.objects.count(), 0, "a profile without proofs ignores them")

    def test_trusted_reviewer_with_a_public_picture_still_waits(self):
        self.trusted()
        self.assertEqual(self.review().json()["status"], "approved")
        Reviewer.objects.update(approved_count=5)
        self.assertEqual(self.review(proofs=[picture()]).json()["status"], "approved")
        Reviewer.objects.update(approved_count=5)
        self.assertEqual(self.review(images=[picture()]).json()["status"], "pending")

    def test_blocked_reviewer_stores_no_pictures(self):
        Reviewer.objects.create(email="reader@example.com", first_name="M", last_name="S", blocked=True)
        self.assertEqual(self.review(images=[picture()]).status_code, 200)
        self.assertEqual(EntryImage.objects.count(), 0)

    def test_thread_costs_the_same_queries_whatever_its_length(self):
        def queries():
            with self.assertNumQueries(3):
                entries, _count = services.thread(self.article)
                return [len(entry.shown_images) for entry in entries]
        self.review(images=[picture()])
        self.approve()
        self.assertEqual(queries(), [1])
        self.review(images=[picture()], email="b@example.com")
        self.review(email="c@example.com")
        self.approve()
        self.assertEqual(queries(), [1, 1, 0])

    def test_form_schema_names_every_field(self):
        html = Template('{% load keel_reviews %}{% keel_reviews_thread article "prop_firm" as r %}'
                        '{{ r.form.rating }}|{{ r.form.criteria.0.name }}|{{ r.form.brokers.0.1 }}|'
                        '{{ r.form.images.max }}').render(Context({"article": self.article}))
        self.assertEqual(html, "required|score_rules|Alpha Markets|3")
        count = next(q for q in fields.form_schema(profile("prop_firm"))["questions"] if q["key"] == "payout_count")
        self.assertEqual((count["when_name"], count["when_value"]), ("q_payout", "yes"))
        self.assertIsNone(fields.form_schema(profile("news"))["images"])

    def test_admin_shows_the_review_and_the_proof_inline(self):
        get_user_model().objects.create_superuser("root", "root@example.com", "x")
        self.review(score_rules="4", q_payout="yes", images=[picture()], proofs=[picture()])
        self.client.login(username="root", password="x")
        self.assertContains(self.client.get("/admin/keel_reviews/entry/?rating=5"), "Useful piece.")
        page = self.client.get(f"/admin/keel_reviews/entry/{Entry.objects.get().pk}/change/")
        self.assertContains(page, "data:image/webp;base64,", count=2)
        self.assertContains(page, "Rules: <strong>4 of 5</strong>")
