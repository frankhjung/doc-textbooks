# Glossary

## Empty-Library Guard

A validation rule that rejects site generation when zero Textbook Editions
are discovered, preventing an accidental empty deploy from overwriting the
published site.

## Flattened Output

The generated static site directory served by GitHub Pages, containing only
copied Textbook Editions, companion Textbook Thumbnails, the generated index
page, and the site stylesheet at a single top-level path.

## Index Entry

A searchable catalogue card on the generated index page rendered directly from a
validated Textbook Edition's title, derived relative link target, optional
Textbook Thumbnail link, and normalised search text.

## Reserved Filename

A site-level filename in the Flattened Output (`index.html` or `public.css`)
that a Textbook Edition or Textbook Thumbnail must never use.

## Textbook Directory

An immediate, non-hidden, non-infrastructure directory at the repository root
that holds source artefacts for a single textbook.

_Avoid_: source folder, book root

## Textbook Edition

The canonical domain record for a self-contained HTML textbook file (and its
optional companion Textbook Thumbnail) across discovery, validation, flattening,
and index rendering. Sibling binary book formats such as PDF and EPUB are not
Textbook Editions.

_Avoid_: discovered book, textbook source

## Textbook Manuscript

An optional Markdown (`.md`) source file located directly inside a Textbook
Directory used to generate a companion `.epub` e-book. Unlike a Textbook
Edition, neither a Textbook Manuscript nor its generated `.epub` is published
into the Flattened Output.

_Avoid_: markdown edition, book markdown

## Textbook Thumbnail

An optional `.jpeg` or `.jpg` cover image located directly inside a Textbook
Directory alongside a Textbook Edition, published into the Flattened Output and
rendered on its Index Entry card.
