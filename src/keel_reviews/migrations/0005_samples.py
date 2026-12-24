from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("keel_reviews", "0004_pages_and_customers")]

    operations = [
        migrations.AddField(
            model_name="entry",
            name="is_sample",
            field=models.BooleanField(
                default=False,
                help_text="Made for judging the design. Only signed-in staff ever see it on the site."),
        ),
    ]
