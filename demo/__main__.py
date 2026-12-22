"""Create the throwaway database, a staff user (demo / demo) and serve the demo on port 8099."""

import django
from django.core.management import call_command

django.setup()

from django.contrib.auth import get_user_model  # noqa: E402

from tests.models import Article  # noqa: E402

call_command("migrate", run_syncdb=True, verbosity=0)
Article.objects.create(pk=1, title="Example Firm")
get_user_model().objects.create_superuser("demo", "demo@example.com", "demo")
call_command("runserver", "0.0.0.0:8099", use_reloader=False)
