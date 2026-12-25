from django.test import SimpleTestCase

from keel_reviews import client


class ClientTest(SimpleTestCase):
    config = {"prefix": "acme", "tokens": {key: "red" for key in client.TOKENS}, "look": {"layout": "band"},
              "texts": {"write": "Rate it"}}

    def test_the_output_carries_only_the_hosts_prefix_and_look(self):
        script, css = client.build(self.config)
        for text in (script, css):
            self.assertNotIn("rvx", text.lower())
            self.assertNotIn("keel", text.lower())
            self.assertNotIn("/*[", text)
        self.assertIn("Rate it", script)
        self.assertIn("dataset.acmePage", script)
        self.assertIn('[data-acme-when]', script)
        self.assertNotIn("sticky", css)
        for hook in ("part-best", "part-weakest", "fact-score", "fact-brokers", "official-label", "official-name"):
            self.assertIn(f'"{hook}"', script)

    def test_a_wrong_configuration_stops_the_build(self):
        for broken in ({"prefix": "A b"}, {"look": {"layout": "none"}}, {"tokens": {}}, {"texts": {"nope": ""}}):
            with self.assertRaises(ValueError):
                client.build({**self.config, **broken})
