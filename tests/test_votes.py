"""Votes, reports, orders and filters, the summary, official replies, the proof mark, JSON-LD and the import."""
import datetime
import io
import json

from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.template import Context, Template
from django.test import override_settings
from django.utils import timezone

from keel_reviews import services
from keel_reviews.models import Entry, EntryImage, EntryVote, OfficialReply, Reviewer

from .models import OldComment
from .test_reviews import SubmitCase


class VotesTest(SubmitCase):
    def entry(self, name="Ada Low", rating=None, verified=False, profile="broker", status=Entry.APPROVED, **values):
        first, last = name.split()
        reviewer, _ = Reviewer.objects.get_or_create(email=f"{first}@example.com".lower(), defaults={
            "first_name": first, "last_name": last, "email_verified_at": timezone.now() if verified else None})
        return Entry.objects.create(
            target=self.article, profile=profile, reviewer=reviewer, first_name=first, last_name=last,
            body=values.pop("body", "Text."), status=status, rating=rating, **values)

    def vote(self, entry, ip="203.0.113.5", headers=None, **data):
        return self.client.post(f"/api/reviews/{entry.pk}/vote", {"kind": "helpful", **data}, REMOTE_ADDR=ip,
                                headers=headers or {})

    def listed(self, **query):
        return self.client.get("/api/reviews/list", {
            "target": services.target_token(self.article, "broker"), **query}).json()

    def test_one_helpful_vote_per_network_and_it_can_be_taken_back(self):
        entry = self.entry()
        self.assertEqual(self.vote(entry).json()["helpful"], 1)
        self.assertEqual(self.vote(entry).json()["helpful"], 1)
        self.assertEqual(self.vote(entry, ip="2001:db8:1:1::1").json()["helpful"], 2)
        self.assertEqual(self.vote(entry, ip="2001:db8:1:1:9::7").json()["helpful"], 2)
        self.assertEqual(self.vote(entry, on="0").json()["helpful"], 1)
        self.assertEqual(self.listed()["entries"][0]["helpful"], 1)

    def test_votes_that_are_refused(self):
        entry, waiting = self.entry(), self.entry("Bo Hill", status=Entry.PENDING)
        self.assertEqual(self.vote(waiting).status_code, 400)
        self.assertEqual(self.vote(entry, kind="love").status_code, 400)
        self.assertEqual(self.vote(entry, ip="").status_code, 400)
        self.assertEqual(self.vote(entry, headers={"Sec-Fetch-Site": "cross-site"}).status_code, 403)
        with override_settings(KEEL_REVIEWS={"profiles": {}, "vote_limit": (2, 600)}):
            self.assertEqual([self.vote(entry).status_code for _ in range(3)], [200, 200, 429])
        self.assertEqual(EntryVote.objects.count(), 1)

    def test_a_report_reaches_staff_and_not_the_page(self):
        entry = self.entry()
        self.vote(entry, kind="report")
        self.vote(entry, kind="report", on="0")
        self.assertEqual(entry.votes.get().kind, "report")
        self.assertNotIn("report", json.dumps(self.listed()["entries"]))
        self.client.force_login(get_user_model().objects.create_superuser("staff", "s@example.com", "x"))
        url = "/admin/keel_reviews/entry/"
        self.assertContains(self.client.get(url, {"reported": "yes"}), "Text.")
        self.client.post(url, {"action": "dismiss_reports", "_selected_action": [entry.pk]})
        self.assertNotContains(self.client.get(url, {"reported": "yes"}), "Text.")

    def test_every_address_is_noindex_whatever_it_answers(self):
        entry = self.entry()
        for path in ("/api/reviews/submit", "/api/reviews/list", f"/api/reviews/{entry.pk}/vote", "/reviews/verify/x"):
            for response in (self.client.get(path), self.client.post(path)):
                self.assertEqual(response["X-Robots-Tag"], "noindex, nofollow", path)
                self.assertIn("no-cache", response["Cache-Control"], path)

    def test_orders_and_filters(self):
        two, none, five = self.entry("Ada Low", 2, True), self.entry("Bo Hill"), self.entry("Cy Ray", 5)
        self.vote(none)
        ids = lambda **query: [row["id"] for row in self.listed(**query)["entries"]]  # noqa: E731
        self.assertEqual(ids(), [two.pk, none.pk, five.pk])
        self.assertEqual(ids(sort="newest"), [five.pk, none.pk, two.pk])
        self.assertEqual(ids(sort="highest"), [five.pk, two.pk, none.pk])
        self.assertEqual(ids(sort="lowest"), [two.pk, five.pk, none.pk])
        self.assertEqual(ids(sort="helpful"), [none.pk, five.pk, two.pk])
        self.assertEqual(ids(sort="password"), ids())
        self.assertEqual((ids(stars="5"), ids(verified="1"), ids(stars="x")), ([five.pk], [two.pk], ids()))
        narrowed = self.listed(stars="5")
        self.assertEqual((narrowed["matches"], narrowed["count"], narrowed["summary"]["rated"]), (1, 3, 2))

    def test_summary_counts_top_level_approved_stars(self):
        self.assertIsNone(self.listed()["summary"]["average"])
        first = self.entry("Ada Low", 5, scores={"fees": 4, "gone": 1})
        self.entry("Bo Hill", 4, scores={"fees": 3})
        self.entry("Cy Ray", 4)
        self.entry("Di Fox", 1, status=Entry.PENDING)
        self.entry("Ed Orr", parent=first)
        with self.assertNumQueries(3):
            entries, count = services.thread(self.article)
        numbers = services.summary(entries, services.get_profile("broker"))
        self.assertEqual(numbers, self.listed()["summary"])
        self.assertEqual((count, numbers["rated"], numbers["average"]), (4, 3, 4.3))
        self.assertEqual([row["count"] for row in numbers["stars"]], [1, 2, 0, 0, 0])
        self.assertEqual(numbers["criteria"], [{"key": "fees", "label": "Fees", "average": 3.5}])

    def test_official_reply_and_proof_mark(self):
        entry, bare = self.entry("Ada Low", 5), self.entry("Bo Hill", 4)
        EntryImage.objects.create(entry=entry, kind=EntryImage.PROOF, data=b"x", width=1, height=1)
        self.client.force_login(get_user_model().objects.create_superuser("staff", "s@example.com", "x"))
        self.client.post("/admin/keel_reviews/entry/", {"action": "verify_proof", "_selected_action": [entry.pk, bare.pk]})
        page = self.client.get(f"/admin/keel_reviews/entry/{entry.pk}/change/")
        self.assertContains(page, "official_replies-TOTAL_FORMS")
        response = self.client.post(f"/admin/keel_reviews/entry/{entry.pk}/change/", {
            "status": "approved", "first_name": "Ada", "last_name": "Low", "body": "Text.", "best_part": "",
            "weakest_part": "", "official_replies-TOTAL_FORMS": "1", "official_replies-INITIAL_FORMS": "0",
            "official_replies-0-kind": "company", "official_replies-0-name": "Example Firm",
            "official_replies-0-body": "Paid on Monday."})
        self.assertEqual(response.status_code, 302)
        shown, plain = self.listed()["entries"]
        self.assertEqual((shown["proof_verified"], plain["proof_verified"]), (True, False))
        self.assertEqual((shown["official"][0]["label"], shown["official"][0]["name"]), ("Company's reply", "Example Firm"))
        services.set_proof_verified(Entry.objects.all(), False)
        self.assertFalse(self.listed()["entries"][0]["proof_verified"])

    def test_json_ld_only_for_rated_profiles_with_a_type(self):
        def drawn(profile):
            return Template('{% load keel_reviews %}{% keel_reviews_thread item profile as reviews %}'
                            '{% keel_reviews_jsonld item profile reviews url="https://example.com/x" %}'
                            ).render(Context({"item": self.article, "profile": profile}))

        self.assertEqual(drawn("broker"), "")
        self.entry("Ada Low", 5, body="Good </script><script>alert(1)</script>")
        self.entry("Bo Hill")
        self.assertEqual(drawn("story"), "")
        html = drawn("broker")
        self.assertEqual(html.count("<"), 2)
        node = json.loads(html.split(">", 1)[1].rsplit("<", 1)[0])
        self.assertEqual((node["@type"], node["name"], node["url"]),
                         ("Organization", "Payout rules change", "https://example.com/x"))
        self.assertEqual((node["aggregateRating"]["ratingValue"], node["aggregateRating"]["reviewCount"]), (5.0, 1))
        self.assertEqual([row["author"]["name"] for row in node["review"]], ["Ada L."])
        self.assertIn("</script>", node["review"][0]["reviewBody"])


class ImportTest(SubmitCase):
    def run_import(self, *args):
        out = io.StringIO()
        call_command("keel_reviews_import", "--source", "tests.oldcomment:post", *args, stdout=out)
        return out.getvalue()

    def test_old_comments_are_copied_once(self):
        day = datetime.datetime(2025, 3, 1, tzinfo=datetime.timezone.utc)
        user = get_user_model().objects.create_user("lena", "Lena@example.com", "x")

        def old(body, **values):
            return OldComment.objects.create(post=self.article, body=body, created_at=day, **{"status": "approved", **values})

        top = old("Top", author_name="Milad  Safaei Jr", author_email="M@example.com")
        reply = old("Reply", parent=top, user=user)
        old("Deep", parent=reply, author_name="Kim")
        old("Junk", status="spam", author_name="Kim", author_email="k@example.com")
        self.assertIn("3 approved, 1 spam", self.run_import())
        self.assertEqual(Entry.objects.count(), 0)
        self.run_import("--apply")
        self.assertIn("4 already copied", self.run_import("--apply"))
        entries = {entry.body: entry for entry in Entry.objects.select_related("reviewer")}
        self.assertEqual(len(entries), 4)
        self.assertEqual((entries["Top"].display_name, entries["Top"].created_at), ("Milad S.", day))
        self.assertEqual((entries["Reply"].parent, entries["Deep"].parent), (entries["Top"], entries["Top"]))
        self.assertEqual((entries["Reply"].reviewer.email, entries["Reply"].first_name), ("lena@example.com", "lena"))
        self.assertTrue(entries["Deep"].reviewer.email.endswith("@import.invalid"))
        self.assertEqual((entries["Junk"].status, entries["Top"].reviewer.approved_count), ("spam", 1))
        self.assertFalse(entries["Top"].reviewer.is_verified)

    def test_a_model_the_profile_does_not_take_is_refused(self):
        with self.assertRaises(CommandError):
            call_command("keel_reviews_import", "--source", "tests.oldcomment:user")
