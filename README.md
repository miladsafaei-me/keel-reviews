# keel-reviews

Comments and reviews on any page of a Django site: news stories, broker and prop firm
reviews, product landings. One engine, one profile per page type. Built for the
SignalBots financial sites and the magazine family (2026-12-18); the approved design
and its phase list live in the PropFirmTech handoff of that date.

**v0.1:** entries on any model, first and last name, email verification with an "Email
verified" mark, one level of replies, a trust rule, a moderation queue in the Django
admin, the anti-spam gate of `keel_web.antispam`.

**v0.2:** stars, stars per criterion, experience questions, the author's brokers, a
deposit band, best and weakest part, and pictures (public, or proof for staff only).

**v0.3:** helpful votes and reports, orders and filters, a summary block, official
replies, the "Proof verified" mark, JSON-LD, and the import of old keel-cms comments.

**v0.4:** reviews on pages with no model (static landings), a ready browser widget cut to the host's prefix and look,
a mail to the staff for each waiting entry, the customer mark, and the queue on a django-unfold admin.

**v0.5:** sample reviews only signed-in staff see, a slider in place of the home strip, and a link to one review.

## Install

```
keel-reviews @ git+https://github.com/miladsafaei-me/keel-reviews@v0.5.0
keel-web[antispam] @ git+https://github.com/miladsafaei-me/keel-web@v0.16.0
```

```python
INSTALLED_APPS += ["django.contrib.contenttypes", "keel_reviews"]

KEEL_REVIEWS = {
    "profiles": {
        # The models an entry of this profile may hang off ("app_label.model", lower case).
        "news": {"targets": ["keel_cms.newspost", "keel_cms.post"]},
    },
}
```

```python
# urls.py: the four public addresses, at the site root
path("", include("keel_reviews.urls")),
```

```python
# admin.py: the moderation queue, on the host's own admin site
from keel_reviews.admin import register
register(admin.site)
```

A host whose admin runs on django-unfold registers `keel_reviews.admin_unfold.register` instead.

```python
# urls.py: the staff pages, inside the host's own panel and before its catch-all
path("admin-os/reviews/", include("keel_reviews.panel_urls")),
```

See "Staff pages" below. Once they are mounted, the Django admin's pages of the same rows redirect to them.

Then `python manage.py migrate keel_reviews`.

## Addresses

| Address | What |
|---|---|
| `POST /api/reviews/submit` | One entry. JSON back: `ok`, `message`, `errors` (field to message, `__all__` for the form), `status` (`pending` or `approved`) |
| `GET /api/reviews/list?target=&page=&sort=&stars=&verified=1` | One page of approved entries with their replies, never an email address. `sort`: `oldest` (default), `newest`, `highest`, `lowest`, `helpful`. `stars` (1 to 5) and `verified` narrow the entries; `matches` counts those, `count` and `summary` describe all. `form=1` adds `antispam`, a fresh form token and captcha, and `form`, the fields the page's profile takes. `latest=1` to `12` instead of a target gives the newest starred entries of all declared pages, each with its page's title and path |
| `POST /api/reviews/<id>/vote` | `kind=helpful` (`on=0` takes it back) or `kind=report`. JSON back: `ok`, `message` and, for a helpful vote, `on` and `helpful`, the new count |
| `/reviews/verify/<token>` | The link in the verification email. Renders `verify_template` with `ok` and `reviewer` |

Every answer, an error included, is `no-cache` and `X-Robots-Tag: noindex, nofollow`.
Keep all four out of the sitemap. Submit and vote take no CSRF token: both are anonymous, so the page holding the form can stay cacheable.

## The form

The host writes its own markup and script under its own prefix. The POST fields:

| Field | What |
|---|---|
| `target` | The signed token from the template tag. Names the model, the key and the profile |
| `first_name`, `last_name`, `email`, `body` | Required. The email is never shown |
| `parent` | Optional, the id of an approved top-level entry to reply to |
| `website` | The honeypot, hidden and empty |
| `form_token`, `captcha_token` | From `antispam` of `GET /api/reviews/list?form=1` (or `keel_web.antispam.issue()` on an uncached page) |
| `captcha` | The answer to the sum (`antispam.captcha.image`, a PNG data URI) |
| `elapsed` | Milliseconds from the form becoming usable to the submit |

```django
{% load keel_reviews %}
{% keel_reviews_thread post "news" as reviews %}
{{ reviews.count }} comments
{% for entry in reviews.entries %}
  {{ entry.display_name }} {% if entry.reviewer.is_verified %}Email verified{% endif %}
  {{ entry.body|linebreaksbr }}
  {% for reply in entry.approved_replies %}...{% endfor %}
{% endfor %}
<input type="hidden" name="target" value="{{ reviews.target }}">
```

`display_name` is the first name and the initial of the last ("Milad S."), `initials`
the two letters for an avatar tile.

### What a profile adds

`reviews.form` is the schema of the profile's form: loop over it and one template serves
every profile. `demo/` has that template with its script and styles; copy it and rename
the prefix.

| Profile key | POST field | Schema | On an entry |
|---|---|---|---|
| `rating`: `None`, `"optional"`, `"required"` | `rating`, 1 to 5 | `form.rating`, `form.stars` | `entry.rating` |
| `criteria`: `(key, label)` pairs | `score_<key>`, 1 to 5, optional | `form.criteria` | `entry.criteria` (`label`, `score`) |
| `questions`: see below | `q_<key>` | `form.questions` | `entry.facts` (`label`, `value`) |
| `brokers`: `True` | `brokers` (repeated), `broker_other` | `form.brokers`, `form.broker_other` | `entry.trades_with` (names) |
| `deposit`: `True` | `deposit` | `form.deposit` | `entry.deposit_label` |
| `best_weakest`: `True` | `best_part`, `weakest_part` | `form.best_weakest`, `form.part_max` | the same names |
| `images`: how many, `proofs`: `True` | files `images`, `proofs` (counted together) | `form.images` | `entry.shown_images` (`file.url`, `thumb.url`, 320 px square) |

A question is a dict of `key`, `label`, `type` (`"choice"` with `choices`, `"yes_no"`,
`"number"` with `min` and `max`), optionally `required`, and `when: (key, value)` to ask it
only after that earlier answer. Keys are stored; never rename a live one.

`keel_reviews.presets` has `NEWS`, `BROKER`, `PROP_FIRM` and `PRODUCT`:

```python
from keel_reviews import presets
KEEL_REVIEWS = {
    "profiles": {"broker": {**presets.BROKER, "targets": ["brokers.broker"]}},
    "brokers": "mysite.brokers.review_choices",   # returns (key, label) pairs
}
```

A reply is text only: these fields are ignored on it. A field the profile does not
declare is ignored too.

### Pictures

JPEG, PNG or WebP. Each is stored upright, at most 1600 px on its long side, as WebP
without metadata, in the database. So a waiting picture has no address, and a proof
never gets one: the admin draws both into its own page. Approving the entry writes the
public ones and their thumbnails to the media storage (`<image_dir>/<year>/<month>/`);
moderating it away, or deleting it, deletes the files. The web server must accept a
body of `images` times `image_max_mb` (16 MB with the presets).

## Votes, summary, official replies

- **Votes.** One "helpful" and one report per network address and entry, kept as a one-way
  code that differs per entry, so no cookie is set. `entry.helpful_count` is counted from
  the votes. A host that caches pages by a digest of the content tables leaves `EntryVote`
  out of it, or every vote renders its pages again.
- **Reports** reach staff only: a column and a "reported" filter in the queue, and an action
  that dismisses them. No number of reports hides an entry by itself.
- **Order and filters.** The demo sorts and filters the entries already in the page, so no
  address changes. The list endpoint takes the same orders for a page that loads in parts.
- **Summary.** `reviews.summary`: `rated`, `average` (None without stars), `stars` (5 down to
  1 with `count` and `percent`) and `criteria` (`label`, `average`).
- **Official reply.** Written on the entry's page in the admin, at most one from the editors
  and one from the company: `entry.official_replies.all` (`name`, `get_kind_display`, `body`).
- **Proof verified.** An admin action, only for an entry that carries a proof picture:
  `entry.proof_verified_at`.
- **JSON-LD.** A profile's `schema` names the schema.org type (`BROKER` and `PROP_FIRM`:
  `Organization`, `PRODUCT`: `SoftwareApplication`, `NEWS`: none). Merge `reviews.schema`
  (`aggregateRating`, `review`) into the node the page already has. A page without one draws it
  whole: `{% keel_reviews_jsonld item "broker" reviews url=page_url %}`. Google shows no stars
  for an organisation rated on its own site, and wants `offers` on a software application.

## Pages with no model

A static landing has no row to hang an entry off. Declare it, and name it by its path:

```python
KEEL_REVIEWS = {
    "profiles": {"tool": {**presets.PRODUCT, "targets": ["keel_reviews.page"]}},
    "pages": {"/tool": {"title": "The Tool", "profile": "tool"}},   # or a callable, or its dotted path
}
```

The target in every call is then `page:/tool`, in clear: it can only name a declared page. The row is made on first use.

### The widget

```
PYTHONPATH=<keel-reviews>/src python -m keel_reviews.client reviews.json out/
```

writes `reviews-widget.js` (an ES module exporting `mount(element, stylesheet_url)`) and `reviews-widget.css`, both with
the host's own prefix and none of this package's name. The configuration holds `prefix` (lower-case letters and digits),
`tokens` (every name in `client.TOKENS`, usually the host's own custom properties), `look` (the choices in
`client.LOOK`), `star` (the star's cut, 0.38 to 0.6), `texts` (any of `client.TEXTS`) and `css` (rules added at the
end). The parts a host may want to style apart carry their own class beside the shared one: `act-helpful`, `act-reply`,
`act-report`, `part-best`, `part-weakest`, `fact-score`, `fact-brokers`, `official-label`, `official-colon` and
`official-name`. It needs a browser from 2023 on. With the prefix `acme` a page carries one of:

| Markup | Draws |
|---|---|
| `<div data-acme-reviews="full" data-acme-page="/tool"></div>` | Numbers, list and form; the numbers join the page's own `SoftwareApplication` or `Product` JSON-LD node by its `@id` |
| `<div data-acme-reviews="line" data-acme-page="/tool" data-acme-anchor="reviews"></div>` | One line, the average with a link to the full section; nothing while there is no review |
| `<section data-acme-reviews="strip" data-acme-anchor="reviews"><div hidden>heading, <div data-acme-place></div></div></section>` | A slider of up to twelve reviews, every page's newest before any page's second; each card leads to `<page>#<anchor>-<id>`. Stays hidden while there is none |

A `full` element sits inside an element with an `id`, the section's anchor, and each review gets `<id>-<number>`. An
address ending that way opens on its review. The review is not in the page yet, so the page's script first scrolls to
the section named before the number.

Load the module when the element comes near the screen, so the page's own speed does not change. `import()` works on
a page with no script policy. A `strict-dynamic` policy with hashes blocks `import()`, so there the page's script adds the
file as a module script and then sends the element an event (with Trusted Types on, the address needs a policy):

```js
const policy = window.trustedTypes ? trustedTypes.createPolicy("acme-reviews", { createScriptURL: (url) => url }) : null;
const script = document.createElement("script");
script.type = "module";
script.src = policy ? policy.createScriptURL(url) : url;
script.addEventListener("load", () => spot.dispatchEvent(new CustomEvent("acme-mount", { bubbles: true, detail: cssUrl })));
document.head.append(script);
```

`/tool` in the demo
shows it, and `/tool/1` and `/tool/2` two other looks.

## Sample reviews

For judging a live page's design: `manage.py keel_reviews_samples samples.json` (or `-` for standard input) loads them,
`--clear` removes them with their pictures. The command's docstring names every field. Only a request from a signed-in
staff member ever gets a sample (`services.shows_samples`), with a line above the list that says so. A visitor's list,
count, average, slider and JSON-LD never hold one, and no setting changes that: an invented review shown to a visitor is
a false one. A server-rendered page must not be cached for a request with a session.

A host that draws its own slider on the server calls `services.latest_of(profile, [querysets], limit, samples=...)`.

## Old comments

`manage.py keel_reviews_import` copies keel-cms's `Comment` and `NewsComment` (or any model of
the same shape, `--source blog.comment:post`) into entries, with their dates, status and
authors. It writes nothing without `--apply`, never changes the old rows, and a second run
copies only what is new.

## Moderation and trust

A new entry waits as `pending`. The first submission from an unverified address
sends the verification link (at most one per `verify_resend_seconds`). A reviewer
whose email is verified and who has `trust_after` approved entries (default 2) is
trusted: their next entries are approved at once. A blocked reviewer's entries are
stored as `spam`, without their pictures, and the reviewer is told nothing. An entry
with a public picture always waits, whoever sent it.

`keel_reviews.services.moderate(queryset, status)` changes status and keeps each
reviewer's approved count true; the admin actions use it.

## Staff pages (`keel_reviews.panel`)

Every entry, the waiting ones, the reported ones, one entry, the reviewers and one reviewer, drawn in the host's
panel. Approve, Reject and Spam in a list change the row in place, with Undo; without the script the same forms post
and come back. A bulk bar does the same for chosen rows, and also proofs, reports and deleting.

- **Shell.** `KEEL_REVIEWS["panel"]`: `base_template` (default keel-web's `keel_web_admin/base_admin.html`), `render`
  (default `keel_web.admin_shell.context.render_panel`) and `words` (`entry`, `entries`, `person`, `people`). A host
  with its own shell names its base template and `"django.shortcuts.render"`. That template needs the blocks
  `extra_head`, `page_actions`, `content` and `extra_js`, and shows `page_title`, `page_pretitle`, `page_subtitle`.
- **Colours.** `panel.css` reads the ramps of the TailAdmin panels (`--color-brand-*`, `--color-gray-*`,
  `--color-success-*`, `--color-warning-*`, `--color-error-*`) and `.dark`, so nothing is compiled again per host.
- **Sidebar.** `keel_reviews.panel.nav_items(icons)` gives its four entries.
- **Access.** Signed-in staff with the change permission of the model; deleting needs the delete permission. Every
  page is noindex and never cached. The notice mail links to the entry's page here.

## Settings (`KEEL_REVIEWS`, all optional but `profiles`)

| Key | Default | What |
|---|---|---|
| `profiles` | `{}` | Profile name to `{"targets": [...], "replies": True}` and the keys of "What a profile adds" |
| `trust_after` | `2` | Approved entries before a verified reviewer skips the queue. `None` turns trust off |
| `name_max`, `body_min`, `body_max` | `60`, `2`, `4000` | Field limits |
| `brokers` | `None` | The broker list: `(key, label)` pairs, a callable returning them, or its dotted path |
| `deposit_bands` | under $100, to $1k, to $10k, over | `(key, label)` pairs |
| `part_max` | `160` | Characters of the best and weakest part (300 at most) |
| `image_max_mb`, `image_max_side`, `image_max_pixels`, `image_dir` | `5`, `1600`, 50 million, `"reviews"` | Picture limits and folder |
| `page_size` | `20` | Top-level entries per list page |
| `antispam_scope`, `ip_limit`, `email_limit` | `"review"`, `(5, 600)`, `(5, 3600)` | The gate's counters |
| `vote_limit` | `(30, 600)` | Votes and reports per address, over all entries |
| `verify_max_age`, `verify_resend_seconds` | 7 days, 10 minutes | The verification link |
| `send_mail` | `keel_reviews.mail.default_send` | Dotted path to a callable taking `subject`, `to`, `template` (no extension), `context` |
| `verify_email_template` | `keel_reviews/email/verify` | The email; the default sender renders `<template>.txt` |
| `verify_template` | `keel_reviews/verify.html` | The landing page of the link |
| `pages` | `{}` | Path to `{"title", "profile"}` for pages with no model, a callable, or its dotted path |
| `notify` | `[]` | Addresses told of each waiting entry, with a link to it in the admin |
| `notify_email_template`, `notify_limit` | `keel_reviews/email/notify`, `(20, 3600)` | That mail (context: `entry`, `target_title`, `admin_url`) and its ceiling |
| `customer_check`, `customer_label` | `None`, `"Customer"` | A callable `(email, target)` or its dotted path; true puts the label on a confirmed reviewer's entries |
| `messages` | `{}` | The answers a visitor reads, any of `pending`, `approved`, `verify` (keeps `{email}`), `check`, `closed` |
| `panel` | `{}` | The staff pages' shell and words, see "Staff pages" |
| `site_url` | `""` | Origin for the link in the email; empty builds it from the request |

The email context: `first_name`, `verify_url`, `verify_days`, `target_title`, `target_url`.

## Tests

```
PYTHONPATH=src:.:../keel-web/src DJANGO_SETTINGS_MODULE=tests.settings django-admin test tests
```

## Demo

One page per preset at `http://localhost:8099` with a throwaway database, and the queue at
`/admin/` (demo / demo):

```
PYTHONPATH=src:.:../keel-web/src DJANGO_SETTINGS_MODULE=demo.settings python -m demo
```
