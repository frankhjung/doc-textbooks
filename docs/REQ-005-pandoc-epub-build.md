---
status: completed
---

# REQ-005: Pandoc Markdown-to-EPUB Build Target

We added an opt-in `make epub` build target and pattern rule (`%.epub: %.md`)
to [Makefile](../Makefile), driven by `pandoc` (`-f markdown -t epub3`) and a
reader-adaptive root stylesheet ([epub.css](../epub.css)), replacing the manual
Calibre `ebook-convert --enable-heuristics` command previously documented in
[README.md](../README.md).

Inspecting existing repository outputs showed that `ebook-convert` with
Calibre's default Markdown extensions left fenced Haskell code blocks as plain
paragraphs and unwrapped code comments into italics, whereas `pandoc` preserved
all fenced code blocks with static syntax highlighting, semantic tables, native
MathML, and embedded figures.

## Considered Options

- **Calibre `ebook-convert` with `--markdown-extensions`:** Rejected because
  `pandoc` produces cleaner EPUB 3 navigation (`nav.xhtml`), native MathML, and
  built-in static code highlighting without relying on heuristic text munging.
- **Reusing the interactive HTML `<style>` block or `public.css`:** Rejected
  because [public.css](../public.css) styles only the catalogue index, while the
  HTML editions hardcode light-mode colours and custom interactive classes that
  break e-reader dark and sepia themes.
- **Dedicated Python EPUB wrapper script:** Rejected because GNU Make pattern
  rules with `.SECONDEXPANSION:` handle incremental rebuilds, YAML front matter
  fallback detection, and companion cover matching without adding Python code
  or CI runtime dependencies.

## Consequences

- `make epub` builds every Textbook Manuscript (`<dir>/*.md`) into a sibling
  `.epub`, while `make <dir>/<book>.epub` or `make epub BOOK=...` targets a
  single book with optional `TITLE`, `AUTHOR`, `EPUB_LANG`, and `COVER`
  overrides.
- Neither `default` nor `clean` invokes or deletes `.epub` artefacts, keeping
  GitHub Actions Python-only and protecting committed EPUBs that have no
  Markdown manuscript.
- [epub.css](../epub.css) sits at the repository root alongside
  [public.css](../public.css) and is ignored by `discover_books` in
  [build_site.py](../scripts/build_site.py).
