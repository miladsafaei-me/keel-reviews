from django.db import models


class Article(models.Model):
    title = models.CharField(max_length=100)

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return f"/news/{self.pk}"


class Other(models.Model):
    title = models.CharField(max_length=100)


def broker_choices():
    return [("alpha", "Alpha Markets"), ("beta", "Beta Trade"), ("gamma", "Gamma FX")]


class OldComment(models.Model):
    """The shape of keel-cms's Comment, for the import command."""

    post = models.ForeignKey(Article, on_delete=models.CASCADE, related_name="old_comments")
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.CASCADE)
    user = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL)
    author_name = models.CharField(max_length=150, blank=True)
    author_email = models.EmailField(blank=True)
    body = models.TextField()
    status = models.CharField(max_length=20, default="pending")
    created_at = models.DateTimeField()
