import json
import tempfile
from base64 import b64encode
from io import BytesIO, StringIO

from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.template import Context, Template
from django.test import RequestFactory

from keel_reviews import services
from keel_reviews.models import Entry, EntryImage, EntryVote, Reviewer

from .models import Article
from .test_reviews import SubmitCase


def picture():
    from PIL import Image
    out = BytesIO()
    Image.new("RGB", (400, 300), "teal").save(out, "PNG")
    return b64encode(out.getvalue()).decode()


ROW = {"page": "/tool", "first_name": "Sam", "last_name": "Ple", "body": "A sample.", "rating": 5}


class SampleTest(SubmitCase):
    def load(self, *rows):
        with tempfile.NamedTemporaryFile("w", suffix=".json") as file:
            json.dump(rows, file)
            file.flush()
            call_command("keel_reviews_samples", file.name, stdout=StringIO())

    def answer(self, **query):
        return self.client.get("/api/reviews/list", query or {"target": "page:/tool"}).json()

    def sign_in(self, **flags):
        user = get_user_model().objects.create_user(f"u{len(flags)}{flags}"[:30], password="x", **flags)
        self.client.force_login(user)
        return user

    def full_row(self):
        return {**ROW, "scores": {"ease": 4}, "answers": {"plan": "paid"}, "brokers": ["alpha"], "best_part": "Fast",
                "weakest_part": "Docs", "days_ago": 9, "verified": True, "customer": True, "helpful": 3,
                "pictures": [picture()], "official": {"kind": "company", "name": "Support", "body": "Thanks."},
                "replies": [{"first_name": "Al", "last_name": "So", "body": "Same here.", "days_ago": 2}]}

    def test_visitors_and_plain_users_never_see_a_sample(self):
        self.load(self.full_row())
        for sign_in in (None, {}):
            if sign_in is not None:
                self.sign_in()
            page, latest = self.answer(), self.answer(latest="12")
            self.assertEqual((page["count"], page["samples"], page["entries"], page["schema"]), (0, 0, [], None))
            self.assertIsNone(page["summary"]["average"])
            self.assertEqual((latest["count"], latest["entries"]), (0, []))
        entry = Entry.objects.get(parent=None)
        self.assertEqual(self.client.post(f"/api/reviews/{entry.pk}/vote", {"kind": "helpful"}).status_code, 400)

    def test_staff_see_every_part_and_no_structured_data(self):
        self.load(self.full_row())
        self.sign_in(is_staff=True)
        page = self.answer()
        entry = page["entries"][0]
        self.assertEqual((page["count"], page["samples"], page["schema"]), (2, 2, None))
        self.assertEqual((entry["rating"], entry["helpful"], entry["verified"], entry["best_part"]), (5, 3, True, "Fast"))
        self.assertTrue(entry["customer"] and entry["images"] and entry["official"] and entry["replies"])
        self.assertEqual(self.answer(latest="12")["entries"][0]["page"]["url"], "/tool")

    def test_a_real_review_is_unchanged_beside_a_sample(self):
        self.load(ROW)
        self.assertTrue(self.post(target="page:/tool", rating="4", brokers=["alpha"]).json()["ok"])
        services.moderate(Entry.objects.filter(is_sample=False), Entry.APPROVED)
        page = self.answer()
        self.assertEqual((page["count"], page["summary"]["average"]), (1, 4.0))
        self.assertEqual(page["schema"]["aggregateRating"]["reviewCount"], 1)

    def test_loading_again_replaces_and_clear_removes_everything(self):
        self.load(self.full_row(), ROW)
        self.load(self.full_row())
        self.assertEqual((Entry.objects.count(), EntryImage.objects.count(), EntryVote.objects.count()), (2, 1, 3))
        call_command("keel_reviews_samples", clear=True, stdout=StringIO())
        self.assertEqual((Entry.objects.count(), EntryImage.objects.count(), Reviewer.objects.count()), (0, 0, 0))

    def test_a_bad_row_writes_nothing(self):
        for bad in ({"page": "/nope"}, {"rating": 9}, {"scores": {"nope": 5}}, {"answers": {"plan": "nope"}}):
            with self.assertRaises(CommandError):
                self.load(ROW, {**ROW, **bad})
        self.assertEqual(Entry.objects.count(), 0)

    def test_the_template_tag_reads_the_request(self):
        article = Article.objects.first() or Article.objects.create(title="A")
        self.load(ROW)
        entry = Entry.objects.get()
        content_type = services.ContentType.objects.get_for_model(Article)
        Entry.objects.filter(pk=entry.pk).update(content_type=content_type, object_id=str(article.pk), profile="story")
        template = Template("{% load keel_reviews %}{% keel_reviews_thread a 'story' as r %}{{ r.count }}{{ r.samples }}")
        request = RequestFactory().get("/")
        self.assertEqual(template.render(Context({"a": article})), "0False")
        self.assertEqual(template.render(Context({"a": article, "request": request})), "0False")
        request.user = self.sign_in(is_staff=True)
        self.assertEqual(template.render(Context({"a": article, "request": request})), "1True")
        self.assertEqual(services.latest_of("story", [Article.objects.all()], 5), [])
        self.assertEqual(services.latest_of("story", [Article.objects.all()], 5, samples=True)[0].target, article)
        self.assertEqual(services.latest_of("story", [Article.objects.none()], 5, samples=True), [])


class SliderOrderTest(SubmitCase):
    def test_every_page_comes_before_any_page_comes_twice(self):
        content_type = services.ContentType.objects.get_for_model(Article)
        reviewer = Reviewer.objects.create(email="a@example.com", first_name="A", last_name="B")
        for key in ("1", "1", "1", "2"):
            Entry.objects.create(content_type=content_type, object_id=key, profile="story", reviewer=reviewer,
                                 first_name="A", last_name="B", body="x", status=Entry.APPROVED)
        rows = services.newest_per_target(Entry.objects.all(), 3)
        self.assertEqual({row.object_id for row in rows[:2]}, {"1", "2"})
        self.assertEqual(rows[2].object_id, "1")
