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
