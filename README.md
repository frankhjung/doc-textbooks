# Textbook Static Site

A static site builder that flattens self-contained HTML textbooks and resized
JPEG cover thumbnails into `public/` and generates a searchable catalogue index
for GitHub Pages.

## Quick Start

### Prerequisites

- Python 3.14 or later
- `uv` for locked dependency management (`pyright`, `ruff`, `pytest`, and
  `hypothesis` are installed into `.venv/` via `make sync`)
- GNU Make
- `pandoc` (optional; required only for `make epub`)

### Setup and Local Preview

Sync dependencies, run all quality gates, build `public/`, and serve the
flattened output locally:

```bash
make sync
make check
make test
make build
uv run --frozen python -m http.server --directory public 8000
```

To test empty-library rendering without textbooks present, pass `--allow-empty`
directly to the site builder:

```bash
uv run --frozen python scripts/build_site.py --allow-empty
```

### Make Targets

| Target    | Purpose                                        |
| --------- | ---------------------------------------------- |
| `help`    | Show available Make targets                    |
| `default` | Check, test, and build pages (default goal)    |
| `sync`    | Sync locked Python dependencies into `.venv/`  |
| `format`  | Format Python sources (`ruff`)                 |
| `check`   | Run `ruff` and `pyright` checks                |
| `lint`    | Alias for `check`                              |
| `test`    | Run `pytest` unit and Hypothesis property tests |
| `build`   | Build the flattened static site into `public/` |
| `epub`    | Build EPUB 3 e-books from Textbook Manuscripts |
| `clean`   | Remove generated site output and tool caches   |

## Build and Deployment Workflow

Local builds and the GitHub Actions pipeline follow the same deterministic
stages, using `scripts/build_site.py` for discovery, invariant checks,
thumbnail resizing, atomic temporary staging, flattening, stdlib HTML index
rendering, and stdout progress reporting.

```mermaid
flowchart TD
    src["Source Directories (HTML, JPEG, CSS)"]
    sync["make sync (uv sync --locked)"]
    check["make check (ruff, pyright)"]
    test["make test (pytest + Hypothesis)"]
    build["make build (scripts/build_site.py)"]
    py["Atomic Staging (validate, resize, flatten, render)"]
    pub["public/ (HTML, 320px JPEGs, index, CSS)"]
    pr{"GitHub Event"}
    prDone["PR Verification Complete"]
    upload["Upload Pages Artefact (public/)"]
    deploy["Deploy to GitHub Pages (main / dispatch)"]

    src --> build
    sync --> check --> test --> build --> py --> pub --> pr
    pr -- "pull_request" --> prDone
    pr -- "push to main / workflow_dispatch" --> upload --> deploy
```

## Adding a Textbook

1. Create a new Textbook Directory at the repository root using a lowercase
   slug (for example, `my-textbook/`).
2. Place your self-contained `*.html` Textbook Edition and an optional
   `.jpeg`/`.jpg` Textbook Thumbnail directly inside that directory. Ensure no
   HTML or JPEG filename collides case-insensitively with another book's files
   or matches `index.html` or `public.css`; sibling `.pdf` and `.epub` files
   are ignored by the site builder.
3. Run `make check`, `make test`, and `make build`, then preview `public/`
   before committing.

## Convert a Textbook to EPUB

Use `make epub` to build EPUB 3 e-books from every Textbook Manuscript
(`<dir>/*.md`) using `pandoc` and the reader-adaptive [epub.css](epub.css)
stylesheet:

```bash
make epub
```

To build a single textbook or override metadata and cover art from the command
line:

```bash
make my-textbook/my-textbook.epub
make epub BOOK=my-textbook/my-textbook.md TITLE="Book Title" AUTHOR="Gemini Notebook"
make epub BOOK=my-textbook/my-textbook.md COVER=my-textbook/custom-cover.jpeg
```

Precedence is CLI overrides (`TITLE`, `AUTHOR`, `EPUB_LANG`, `COVER`) over YAML
front matter inside the `.md` file, falling back to the first `#` H1 heading,
`Gemini Notebook`, `en-AU`, and a matching sibling `.jpeg`/`.jpg` cover image.
When authoring new Markdown manuscripts, reserve `#` (H1) headings for chapter
and appendix titles and use `##`/`###` for subsections so EPUB chapter splits
align cleanly.

`epub` is excluded from `make` (`default`) and `make clean` so CI stays
Python-only and committed `.epub` files without a `.md` manuscript are never
deleted.

## Textbooks

The textbooks are hosted on GitHub pages at
<https://frankhjung.github.io/doc-textbooks/>

## Project Documentation

- [Domain Glossary](GLOSSARY.md) — canonical domain definitions
  (`Textbook Directory`, `Textbook Edition`, `Textbook Manuscript`,
  `Textbook Thumbnail`, `Flattened Output`, `Index Entry`,
  `Reserved Filename`, and `Empty-Library Guard`).
- [REQ-001: Initial GitHub Pages Textbook Site][req-001] —
  accepted site architecture, thumbnail rules, CI/CD pipeline, and build
  hygiene.
- [REQ-002: Data-Oriented Site Pipeline][req-002] — accepted data-oriented
  refactoring consolidating the site builder around `TextbookEdition`.
- [REQ-003: Stdlib HTML Index Rendering][req-003] — accepted replacement of
  `Jinja2` and `templates/` with pure Python 3.14 `t`-string HTML rendering.
- [REQ-004: Python-Only Atomic Site Builder][req-004] — accepted
  consolidation of `build.sh` atomic staging and path defaults into
  `scripts/build_site.py`.
- [REQ-005: Pandoc Markdown-to-EPUB Build Target][req-005] — accepted
  `pandoc` EPUB 3 target, `epub.css` stylesheet, and metadata fallback rules.

[req-001]: docs/REQ-001-initial-site.md
[req-002]: docs/REQ-002-data-oriented-pipeline.md
[req-003]: docs/REQ-003-stdlib-html-rendering.md
[req-004]: docs/REQ-004-python-atomic-builder.md
[req-005]: docs/REQ-005-pandoc-epub-build.md
