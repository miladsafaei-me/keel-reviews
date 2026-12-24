# keel-reviews

Comments and reviews on any model of a Django site. Read `README.md` first: it is the contract.

- Business-blind: no site's brand, broker list, prefix or copy in this package. A host plugs in through
  `KEEL_REVIEWS` (profiles, mail sender, templates) and writes its own markup and script under its own prefix.
- The anti-spam gate is `keel_web.antispam`; never copy it here.
- Only the four addresses in `urls.py` exist, all noindex (Milad, 2026-12-23). A new public address (a reviewer page, a
  sort URL) needs his confirmation first; a report is a `kind` of the vote address for that reason.
- The staff pages (`panel_urls.py`) are mounted by the host inside its panel: staff only, noindex. Their look comes from
  the panel's own colour ramps; no brand colour goes into `panel.css`.
- An email address never leaves the server: not in the list endpoint, not in a template tag result.
- Release with `~/www/Keel/keel-kit/scripts/keel-release.sh`; the version guard checks tag and pyproject agree.
