---
status: completed
---

# REQ-003: Stdlib HTML Index Rendering

We replaced `Jinja2` and `templates/index.html.j2` in
[build_site.py](../scripts/build_site.py) with pure standard-library HTML
rendering (`render_index_html`) backed by Python 3.14 `string.templatelib`
`t`-string auto-escaping, removing `--template`, `BuildConfig.template_path`,
and the `templates/` directory. This supersedes
[REQ-001](REQ-001-initial-site.md) items 2 (`templates` exclusion), 10
(`Jinja2` dependency), and the `index.html.j2` mapping.

## Considered Options

- **Minimal or rich `Protocol` renderer interfaces:** Rejected for the same
  reason noted in [REQ-002](REQ-002-data-oriented-pipeline.md) — there is only
  one HTML index output format, so a `Protocol` and stateless adapter class add
  boilerplate without polymorphism.
- **Manual `html.escape()` string formatting:** Rejected because forgetting to
  escape a single interpolated field reintroduces XSS risk, whereas a custom
  `t`-string interpreter escapes every untrusted `Interpolation` structurally
  while admitting explicit `_SafeHtml` fragments only.

## Consequences

- Runtime dependencies drop `Jinja2` and transitive `MarkupSafe`, leaving
  `pillow` as the sole non-dev PyPI dependency.
- All HTML rendering attributes (`entry.title`, `entry.href`,
  `entry.search_text`, `entry.thumbnail_href`) are type-checked by strict
  `pyright` and verified directly by `pytest` and Hypothesis without synthetic
  inline Jinja strings.
