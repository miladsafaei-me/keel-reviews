"""Create the throwaway database, a staff user (demo / demo) and serve the demo on port 8099."""

import django
from django.core.management import call_command

django.setup()

from django.contrib.auth import get_user_model  # noqa: E402

from django.utils import timezone  # noqa: E402

from keel_reviews import presets  # noqa: E402
from keel_reviews.models import Entry, EntryVote, OfficialReply, Page, Reviewer  # noqa: E402
from tests.models import Article  # noqa: E402

call_command("migrate", run_syncdb=True, verbosity=0)
firm = Article.objects.create(pk=1, title="Example Firm")
# Three broker reviews, so the summary, the order and the filters have something to work on.
for number, (first, last, stars, votes, body) in enumerate([
    ("Ada", "Low", 5, 1, "My withdrawal reached the bank in one day."),
    ("Bo", "Hill", 2, 4, "The fee table changed twice in a month and nobody told us."),
    ("Cy", "Ray", 4, 0, "The platform is quick. Support answers in a few hours."),
]):
    author = Reviewer.objects.create(email=f"{first.lower()}@example.com", first_name=first, last_name=last,
                                     email_verified_at=timezone.now() if number != 1 else None)
    entry = Entry.objects.create(
        target=firm, profile="broker", reviewer=author, first_name=first, last_name=last, body=body, rating=stars,
        scores={key: max(1, stars - place % 2) for place, (key, _label) in enumerate(presets.BROKER["criteria"])},
        answers={"withdrawal": "yes"}, deposit="1k_10k", best_part="Fast payouts", weakest_part="High fees",
        status=Entry.APPROVED, proof_verified_at=timezone.now() if number == 0 else None)
    EntryVote.objects.bulk_create(EntryVote(entry=entry, kind="helpful", voter=str(vote)) for vote in range(votes))
    if number == 1:
        OfficialReply.objects.create(entry=entry, kind="company", name="Example Firm", body="We now announce every change by email.")
# The same three on the static landing at /tool, which only knows the widget.
page = Page.objects.create(path="/tool", title="The Tool")
for number, entry in enumerate(Entry.objects.order_by("pk")[:3]):
    entry.pk, entry.target, entry.profile, entry.customer = None, page, "landing", number == 0
    entry.answers, entry.deposit = {"time_used": "1_3m"}, ""
    entry.scores = {key: max(1, entry.rating - place % 2) for place, (key, _label) in enumerate(presets.PRODUCT["criteria"])}
    entry.save()
get_user_model().objects.create_superuser("demo", "demo@example.com", "demo")
call_command("runserver", "0.0.0.0:8099", use_reloader=False)
