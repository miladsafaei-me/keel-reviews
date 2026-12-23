from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("keel_reviews", "0003_votes_and_official_replies")]

    operations = [
        migrations.CreateModel(
            name="Page",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("path", models.CharField(max_length=200, unique=True)),
                ("title", models.CharField(max_length=200)),
            ],
            options={"ordering": ["path"]},
        ),
        migrations.AddField(
            model_name="entry",
            name="customer",
            field=models.BooleanField(
                default=False, help_text="The author was a customer when the email address was last checked."),
        ),
    ]
