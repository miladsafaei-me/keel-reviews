from django.core import mail
from django.test import override_settings
from django.conf import settings

from keel_reviews import services
from keel_reviews.models import Entry, Page, Reviewer

from .test_reviews import SubmitCase


def holds(email, target):
    return email == "reader@example.com" and target.path == "/tool"


def reviews(**extra):
    return override_settings(KEEL_REVIEWS={**settings.KEEL_REVIEWS, **extra})


class PageTargetTest(SubmitCase):
    def setUp(self):
        super().setUp()
        self.target = "page:/tool"

    def test_only_a_declared_page_with_a_page_profile_is_a_target(self):
        for target in ("page:/nope", "page:", "page:/bad"):
            self.assertEqual(self.post(target=target, rating="5").status_code, 400)
            self.assertEqual(self.client.get("/api/reviews/list", {"target": target}).status_code, 400)
        self.assertEqual(Page.objects.count(), 0)

    def test_submit_list_and_latest(self):
        self.assertEqual(self.post().json()["errors"].keys(), {"rating"})
        self.assertTrue(self.post(rating="4", brokers=["alpha"]).json()["ok"])
        entry = Entry.objects.get()
        self.assertEqual((str(entry.target), entry.target.get_absolute_url()), ("The Tool", "/tool"))
        self.assertEqual(self.client.get("/api/reviews/list", {"latest": "3"}).json()["entries"], [])
        services.moderate(Entry.objects.all(), Entry.APPROVED)
        answer = self.client.get("/api/reviews/list", {"target": "page:/tool", "form": "1"}).json()
        self.assertEqual((answer["count"], answer["summary"]["average"]), (1, 4.0))
        self.assertEqual(answer["schema"]["aggregateRating"]["reviewCount"], 1)
        self.assertEqual(answer["form"]["rating"], "required")
        self.assertIn("form_token", answer["antispam"])
        strip = self.client.get("/api/reviews/list", {"latest": "3"}).json()["entries"]
        self.assertEqual(strip[0]["page"], {"title": "The Tool", "url": "/tool"})
        self.assertNotIn("reader@example.com", str(strip))

    def test_notice_goes_out_for_a_waiting_entry_and_stops_at_the_limit(self):
        with reviews(notify=["desk@example.com"], notify_limit=(1, 3600), site_url="https://example.com"):
            self.post(rating="5")
            self.post(rating="5", email="other@example.com")
        notices = [message for message in mail.outbox if message.to == ["desk@example.com"]]
        self.assertEqual(len(notices), 1)
        self.assertIn("https://example.com/admin/keel_reviews/entry/", notices[0].body)

    def test_customer_mark_needs_a_confirmed_address(self):
        with reviews(customer_check="tests.test_pages.holds", customer_label="Licence holder"):
            self.post(rating="5")
            self.assertFalse(Entry.objects.get().customer)
            services.verify(services.verify_token(Reviewer.objects.get()))
            entry = Entry.objects.get()
            self.assertTrue(entry.customer)
            entry.helpful_count = 0
            self.assertEqual(services.serialize(entry)["customer"], "Licence holder")
