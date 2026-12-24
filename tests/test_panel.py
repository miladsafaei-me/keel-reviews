"""The staff pages: who gets in, the three lists, one entry's status, the bulk bar, both edit pages, the old admin."""
import io

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core import mail
from django.test import override_settings
from PIL import Image

from keel_reviews import panel, services
from keel_reviews.models import Entry, EntryImage, EntryVote, OfficialReply, Reviewer

from .settings import KEEL_REVIEWS
from .test_reviews import SubmitCase

SHELL = {**KEEL_REVIEWS, "panel": {"base_template": "tests/panel.html", "render": "django.shortcuts.render"}}
ROOT = "/staff/reviews/"
JSON = {"Accept": "application/json"}


@override_settings(ROOT_URLCONF="tests.panel_urls_conf", KEEL_REVIEWS=SHELL, STATIC_URL="/static/")
class PanelTest(SubmitCase):
    def setUp(self):
        super().setUp()
        self.staff = get_user_model().objects.create_superuser("boss", "boss@example.com", "x")
        self.client.force_login(self.staff)

    def entry(self, name="Ada Low", status=Entry.PENDING, **values):
        first, last = name.split()
        reviewer, _ = Reviewer.objects.get_or_create(
            email=f"{first}@example.com".lower(), defaults={"first_name": first, "last_name": last})
        return Entry.objects.create(target=self.article, profile=values.pop("profile", "broker"), reviewer=reviewer,
                                    first_name=first, last_name=last, body=values.pop("body", "Text."), status=status, **values)

    def shown(self, address="", **query):
        response = self.client.get(ROOT + address, query)
        self.assertEqual(response.status_code, 200)
        return [entry.first_name for entry in response.context["entries"]]

    def test_only_staff_with_the_permission_get_in(self):
        entry = self.entry()
        addresses = ["", "waiting/", "reported/", f"{entry.pk}/", "people/", f"people/{entry.reviewer_id}/"]
        helper = get_user_model().objects.create_user("helper", password="x", is_staff=True)
        for user, expected in ((None, 302), (helper, 403)):
            self.client.force_login(user) if user else self.client.logout()
            for address in addresses:
                self.assertEqual(self.client.get(ROOT + address).status_code, expected, address)
            self.assertEqual(self.client.post(f"{ROOT}{entry.pk}/status/", {"status": "approved"}).status_code, expected)
            self.assertEqual(self.client.post(f"{ROOT}action/", {"entry": entry.pk, "action": "delete"}).status_code, expected)
        entry.refresh_from_db()
        self.assertEqual(entry.status, Entry.PENDING)
        helper.user_permissions.add(Permission.objects.get(codename="change_entry"))
        self.client.force_login(get_user_model().objects.get(pk=helper.pk))
        self.assertEqual(self.client.get(ROOT).status_code, 200)
        self.assertNotContains(self.client.get(f"{ROOT}{entry.pk}/"), "Delete for good")
        self.assertEqual(self.client.post(f"{ROOT}action/", {"entry": entry.pk, "action": "delete"}).status_code, 403)
        self.assertEqual(self.client.get(f"{ROOT}people/").status_code, 403)

    def test_the_lists_the_counts_and_the_filters(self):
        self.entry("Ada Low", rating=5)
        kept = self.entry("Bo Hill", status=Entry.APPROVED, body="Slow payout", rating=2)
        self.entry("Cy Ray", status=Entry.SPAM)
        self.entry("Di Fox", status=Entry.APPROVED, is_sample=True)
        EntryVote.objects.create(entry=kept, kind=EntryVote.REPORT, voter="a")
        EntryVote.objects.create(entry=kept, kind=EntryVote.REPORT, voter="b")
        self.assertEqual(self.shown(), ["Di", "Cy", "Bo", "Ada"])
        self.assertEqual(self.shown(order="oldest"), ["Ada", "Bo", "Cy", "Di"])
        self.assertEqual(self.shown("waiting/"), ["Ada"])
        self.assertEqual(self.shown("reported/"), ["Bo"])
        self.assertEqual(self.shown(status="approved"), ["Di", "Bo"])
        self.assertEqual(self.shown(status="approved", made="readers"), ["Bo"])
        self.assertEqual(self.shown(q="bo@example payout"), ["Bo"])
        self.assertEqual(self.shown(stars="5"), ["Ada"])
        self.assertEqual(self.shown(status="nonsense", stars="9", page="x"), ["Di", "Cy", "Bo", "Ada"])
        response = self.client.get(ROOT)
        self.assertEqual(response["X-Robots-Tag"], "noindex, nofollow")
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual({tab["label"]: tab["count"] for tab in response.context["tabs"]},
                         {"All": 4, "Waiting": 1, "Approved": 2, "Rejected": 0, "Spam": 1, "Reported": 1})

    def test_a_list_costs_the_same_queries_whatever_it_holds(self):
        self.entry()
        with self.assertNumQueries(8):
            self.shown()
        for number in range(12):
            self.entry(f"N{number} Low")
        with self.assertNumQueries(8):
            self.assertEqual(len(self.shown()), 13)

    def test_approve_from_the_list_answers_the_script_and_the_plain_form(self):
        entry = self.entry()
        response = self.client.post(f"{ROOT}{entry.pk}/status/", {"status": "approved"}, headers=JSON)
        self.assertEqual(response.json()["status"], "approved")
        self.assertEqual(response.json()["counts"]["pending"], 0)
        entry.refresh_from_db()
        self.assertEqual((entry.status, entry.reviewer.approved_count), (Entry.APPROVED, 1))
        self.assertIsNotNone(entry.approved_at)
        back = self.client.post(f"{ROOT}{entry.pk}/status/", {"status": "pending", "next": ROOT + "waiting/"})
        self.assertRedirects(back, ROOT + "waiting/")
        entry.reviewer.refresh_from_db()
        self.assertEqual(entry.reviewer.approved_count, 0)
        away = self.client.post(f"{ROOT}{entry.pk}/status/", {"status": "spam", "next": "https://evil.example/"})
        self.assertRedirects(away, ROOT)
        self.assertEqual(self.client.post(f"{ROOT}{entry.pk}/status/", {"status": "x"}, headers=JSON).status_code, 400)
        self.assertEqual(self.client.get(f"{ROOT}{entry.pk}/status/").status_code, 405)

    def test_the_bulk_bar(self):
        one, two = self.entry("Ada Low"), self.entry("Bo Hill")
        EntryImage.objects.create(entry=one, kind=EntryImage.PROOF, data=b"x", width=1, height=1)
        EntryVote.objects.create(entry=one, kind=EntryVote.REPORT, voter="a")

        def act(action, *entries):
            return self.client.post(ROOT + "action/", {"entry": [row.pk for row in entries], "action": action}, follow=True)

        self.assertContains(act("approved", one, two), "2 reviews now approved.")
        self.assertContains(act("verify_proof", one, two), "Proof verified on 1 of 2.")
        self.assertContains(act("dismiss_reports", one, two), "1 report dismissed.")
        self.assertContains(act("approved"), "Choose at least one review first.")
        self.assertContains(act("", one), "Choose what to do first.")
        self.assertContains(act("delete", one), "1 review deleted.")
        self.assertEqual(Entry.objects.get(), two)
        self.assertEqual(Reviewer.objects.get(email="ada@example.com").approved_count, 0)

    def test_edit_saves_the_text_the_status_and_an_official_reply(self):
        entry = self.entry(rating=4, scores={"fees": 3}, best_part="Fast", body="Old text")
        picture = io.BytesIO()
        Image.new("RGB", (40, 30), "navy").save(picture, "WEBP")
        for kind in (EntryImage.PUBLIC, EntryImage.PROOF):
            EntryImage.objects.create(entry=entry, kind=kind, data=picture.getvalue(), width=40, height=30)
        address = f"{ROOT}{entry.pk}/"
        page = self.client.get(address)
        self.assertContains(page, "data:image/webp;base64,", count=2)
        self.assertContains(page, "Mark the proof as verified")
        form = {"status": "approved", "first_name": "Ada", "last_name": "Lowe", "body": "New text", "best_part": "Fast",
                "weakest_part": "", "official-TOTAL_FORMS": 1, "official-INITIAL_FORMS": 0, "official-MIN_NUM_FORMS": 0,
                "official-MAX_NUM_FORMS": 2, "official-0-kind": "editor", "official-0-name": "News Desk",
                "official-0-body": "Thank you."}
        self.assertContains(self.client.post(address, {**form, "body": ""}), "This field is required.")
        self.assertRedirects(self.client.post(address, form), address)
        entry.refresh_from_db()
        self.assertEqual((entry.body, entry.last_name, entry.status), ("New text", "Lowe", Entry.APPROVED))
        self.assertIsNotNone(entry.approved_at)
        self.assertTrue(entry.images.get(kind=EntryImage.PUBLIC).file)
        self.assertFalse(entry.images.get(kind=EntryImage.PROOF).file)
        reply = OfficialReply.objects.get()
        again = self.client.get(address)
        self.assertContains(again, "Remove this reply when I save")
        self.assertEqual(again.context["replies"].forms[1].initial, {"kind": "company"})
        self.client.post(address, {**form, "official-INITIAL_FORMS": 1, "official-0-id": reply.pk, "official-0-DELETE": "on"})
        self.assertFalse(OfficialReply.objects.exists())

    def test_an_empty_official_reply_is_left_out(self):
        entry = self.entry()
        response = self.client.post(f"{ROOT}{entry.pk}/", {
            "status": "pending", "first_name": "Ada", "last_name": "Low", "body": "Text.", "official-TOTAL_FORMS": 1,
            "official-INITIAL_FORMS": 0, "official-0-kind": "editor", "official-0-name": "", "official-0-body": ""})
        self.assertRedirects(response, f"{ROOT}{entry.pk}/")
        self.assertFalse(OfficialReply.objects.exists())

    def test_the_people_pages(self):
        person = self.entry("Ada Low", body="Hers").reviewer
        self.entry("Bo Hill")
        address = f"{ROOT}people/{person.pk}/"
        self.assertContains(self.client.get(ROOT + "people/", {"q": "ada"}), "ada@example.com")
        self.assertNotContains(self.client.get(ROOT + "people/", {"q": "ada"}), "bo@example.com")
        self.assertContains(self.client.get(address), "Hers")
        self.assertRedirects(self.client.post(address, {"first_name": "Adele", "last_name": "Low", "blocked": "on"}), address)
        person.refresh_from_db()
        self.assertEqual((person.first_name, person.blocked), ("Adele", True))
        self.assertContains(self.client.get(ROOT + "people/", {"state": "blocked"}), "ada@example.com")
        self.client.post(f"{address}block/", {"blocked": "0"})
        person.refresh_from_db()
        self.assertFalse(person.blocked)
        self.assertRedirects(self.client.post(f"{address}delete/"), ROOT + "people/")
        self.assertEqual([entry.first_name for entry in Entry.objects.all()], ["Bo"])

    def test_the_old_admin_pages_and_the_notice_lead_here(self):
        entry = self.entry()
        old = "/admin/keel_reviews/"
        for address, twin in ((f"{old}entry/", ROOT), (f"{old}entry/?status__exact=pending", ROOT + "waiting/"),
                              (f"{old}entry/?reported=yes", ROOT + "reported/"), (f"{old}entry/add/", ROOT),
                              (f"{old}entry/{entry.pk}/change/", f"{ROOT}{entry.pk}/"),
                              (f"{old}entry/{entry.pk}/delete/", f"{ROOT}{entry.pk}/"),
                              (f"{old}reviewer/", ROOT + "people/"),
                              (f"{old}reviewer/{entry.reviewer_id}/change/", f"{ROOT}people/{entry.reviewer_id}/")):
            self.assertRedirects(self.client.get(address), twin)
        with override_settings(KEEL_REVIEWS={**SHELL, "notify": ["desk@example.com"], "site_url": "https://example.com"}):
            self.assertTrue(services.notify(None, entry))
        self.assertIn(f"https://example.com{ROOT}{entry.pk}/", mail.outbox[-1].body)

    def test_the_words_and_the_sidebar_are_the_hosts(self):
        words = {"entry": "comment", "entries": "comments", "people": "commenters"}
        with override_settings(KEEL_REVIEWS={**SHELL, "panel": {**SHELL["panel"], "words": words}}):
            self.assertContains(self.client.get(ROOT), "All comments")
            self.assertEqual([(item["label"], item["url"]) for item in panel.nav_items()], [
                ("All comments", ROOT), ("Waiting comments", ROOT + "waiting/"),
                ("Reported comments", ROOT + "reported/"), ("Commenters", ROOT + "people/")])
        self.assertEqual(panel.nav_items({"reported": "filter"})[2]["icon"], "filter")
