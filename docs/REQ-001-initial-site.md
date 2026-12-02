---
status: completed
---

# REQ-001: Initial GitHub Pages Textbook Site

## Objective

Publish the textbook collection as a GitHub Pages site featuring a searchable
index page with resized cover thumbnails and a flattened static `public/`
output directory.

## Functional Requirements

1. *(Superseded by [REQ-004](REQ-004-python-atomic-builder.md))* A thin shell
   entrypoint must validate prerequisites, stage output atomically using a
   temporary directory with deterministic cleanup, and invoke the standalone
   Python site builder.
2. The Python site builder must discover every candidate textbook directory at
   the repository root, excluding hidden, underscore-prefixed, and
   infrastructure directories (`docs`, `public`, `scripts`, `tests`; `templates`
   was later removed in [REQ-003](REQ-003-stdlib-html-rendering.md)).
3. Only self-contained `*.html` files and companion `.jpeg`/`.jpg` cover
   thumbnails located directly inside each textbook directory may be flattened
   into `public/`; sibling `.pdf` and `.epub` files must not be published.
4. When a textbook directory contains a single JPEG, it must be paired with
   every HTML edition in that directory. When multiple JPEGs exist, matching
   must prefer exact case-insensitive stem match, then separator-normalised
   stem match, then parent directory name match; if none matches, no thumbnail
   is attached.
5. Discovered thumbnails must be resized to at most 320 px wide (preserving
   aspect ratio and EXIF orientation) and re-encoded as optimised JPEG images in
   `public/`.
6. Index entries must use each HTML document's first top-level `<title>` value
   (ignoring comments and nested `<svg>`, `<math>`, `<script>`, `<style>`,
   `<noscript>`, or `<template>` titles) as the visible label (falling back to
   the filename stem when blank or missing) and render decorative thumbnails
   with `alt=""` so screen readers do not announce titles twice.
7. The generated index must provide client-side text search across all listed
   textbook titles and load a modern CSS stylesheet (`public.css`).
8. The build must fail when distinct HTML or JPEG source files collide
   case-insensitively or when any published asset uses a reserved filename
   (`index.html`, `public.css`).
9. The build must fail by default when zero textbook HTML files are discovered,
   with an explicit override flag (`--allow-empty`) reserved for empty-state
   tests.
10. A GitHub Actions pipeline must:
    - sync locked Python dependencies (`pillow`, `pyright`, `ruff`, `pytest`,
      `hypothesis`; `Jinja2` was later removed in
      [REQ-003](REQ-003-stdlib-html-rendering.md)) via `uv`,
    - run all lint, format, and strict type checks (`make check`; shell checks
      were later removed in [REQ-004](REQ-004-python-atomic-builder.md)) on
      both pull requests and `main` pushes,
    - run unit and property-based tests (`make test`),
    - build `public/` (`make build`),
    - upload `public/` as the Pages artefact and deploy to GitHub Pages only on
      non-pull-request runs.
11. Generated build outputs (`public/`, `.public-stage.*`), Python bytecode and
    packaging directories, virtual environments, and test, coverage, or linter
    caches must be excluded from Git via `.gitignore` and removable via
    `make clean`.

## Non-Goals

- Publishing downloadable binary book formats (`.pdf`, `.epub`) into the GitHub
  Pages artefact.
- Generating thumbnails from PDF or HTML content when no JPEG cover exists.
- Parsing HTML documents to rewrite or bundle external or relative asset trees.
- Maintaining per-textbook subdirectories inside `public/`.

## Implementation Mapping

- Project overview and quick start: [README.md](../README.md)
- Build entrypoint: removed `build.sh` (folded into `scripts/build_site.py`
  per [REQ-004](REQ-004-python-atomic-builder.md))
- Python site builder: [build_site.py](../scripts/build_site.py)
- Project manifest: [pyproject.toml](../pyproject.toml)
- Lockfile: [uv.lock](../uv.lock)
- HTML index rendering: removed `templates/index.html.j2` (replaced by stdlib
  rendering per [REQ-003](REQ-003-stdlib-html-rendering.md))
- Task runner: [Makefile](../Makefile)
- Unit and property tests: [test_build_site.py](../tests/test_build_site.py)
- Stylesheet: [public.css](../public.css)
- Pages workflow: [pages.yml](../.github/workflows/pages.yml)
- Git ignore rules: [.gitignore](../.gitignore)
- Domain terminology: [GLOSSARY.md](../GLOSSARY.md)

## Validation Notes

- All domain terms align with [GLOSSARY.md](../GLOSSARY.md).
- Static checks (`ruff` and `pyright` strict mode; `shellcheck` and `shfmt` were
  removed in [REQ-004](REQ-004-python-atomic-builder.md)), `pytest` unit and
  Hypothesis property tests, 320 px JPEG thumbnail resizing, and the full
  atomic `make build` output are verified before deployment.
