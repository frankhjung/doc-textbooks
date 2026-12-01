#!/usr/bin/env python3
"""Build flattened textbook static assets and generate the searchable index."""

import argparse
import html
import re
import shutil
import sys
import tempfile
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from string.templatelib import Interpolation, Template
from typing import assert_never, override
from urllib.parse import quote

from PIL import Image, ImageOps

EXCLUDED_DIRS: frozenset[str] = frozenset({"docs", "public", "scripts", "tests"})
RESERVED_FILENAMES: frozenset[str] = frozenset({"index.html", "public.css"})
JPEG_SUFFIXES: frozenset[str] = frozenset({".jpeg", ".jpg"})
THUMBNAIL_MAX_WIDTH: int = 320
THUMBNAIL_QUALITY: int = 82
DEFAULT_ROOT_DIR: Path = Path(__file__).resolve().parent.parent
DEFAULT_SITE_TITLE: str = "Textbook Index"
DEFAULT_CSS_HREF: str = "public.css"
DEFAULT_EMPTY_MESSAGE: str = "No HTML textbooks were found."
IGNORED_TITLE_ANCESTORS: frozenset[str] = frozenset(
    {"svg", "math", "script", "style", "noscript", "template"}
)
_SLUG_SPLIT_RE: re.Pattern[str] = re.compile(r"[-_\s]+")


@dataclass(frozen=True, slots=True)
class DuplicateFilenameError:
    """Validation failure raised when flattened output filenames collide."""

    normalized_name: str
    paths: tuple[Path, ...]


@dataclass(frozen=True, slots=True)
class ReservedFilenameError:
    """Validation failure raised when a textbook uses a reserved filename."""

    filename: str
    source_path: Path


@dataclass(frozen=True, slots=True)
class EmptyLibraryError:
    """Validation failure raised when no HTML textbooks are discovered."""

    root_dir: Path


type ValidationError = (
    DuplicateFilenameError | ReservedFilenameError | EmptyLibraryError
)


@dataclass(frozen=True, slots=True)
class TextbookEdition:
    """Canonical textbook edition and optional companion cover thumbnail."""

    html_path: Path
    title: str
    thumbnail_path: Path | None = None

    @property
    def href(self) -> str:
        """Return URL-encoded flattened target filename."""
        return quote(self.html_path.name)

    @property
    def search_text(self) -> str:
        """Return lowercased title text for client-side search filtering."""
        return self.title.lower()

    @property
    def thumbnail_href(self) -> str | None:
        """Return URL-encoded flattened thumbnail filename, if present."""
        return (
            quote(self.thumbnail_path.name) if self.thumbnail_path is not None else None
        )


@dataclass(frozen=True, slots=True)
class BuildConfig:
    """CLI configuration for building the flattened textbook site."""

    root_dir: Path
    output_dir: Path
    style_path: Path
    css_href: str
    site_title: str
    allow_empty: bool


class _TitleParser(HTMLParser):
    """Extract text from the first document-level HTML title element."""

    def __init__(self) -> None:
        """Initialise parser state with decoded character references."""
        super().__init__(convert_charrefs=True)
        self._ignored_depth: int = 0
        self._capturing: bool = False
        self._done: bool = False
        self._chunks: list[str] = []

    @property
    def title(self) -> str:
        """Return captured title text with collapsed whitespace."""
        return " ".join("".join(self._chunks).split())

    @override
    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        """Begin capturing when entering the first document title tag."""
        del attrs
        tag_lower = tag.casefold()
        if tag_lower == "title" and not self._done and self._ignored_depth == 0:
            self._capturing = True
        if tag_lower in IGNORED_TITLE_ANCESTORS:
            self._ignored_depth += 1

    @override
    def handle_endtag(self, tag: str) -> None:
        """Stop capturing when leaving an active title element."""
        tag_lower = tag.casefold()
        if tag_lower == "title" and self._capturing:
            self._capturing = False
            self._done = True
        if tag_lower in IGNORED_TITLE_ANCESTORS and self._ignored_depth > 0:
            self._ignored_depth -= 1

    @override
    def handle_data(self, data: str) -> None:
        """Accumulate character data while inside the target title element."""
        if self._capturing:
            self._chunks.append(data)


def parse_html_title(raw_html: str, *, fallback: str) -> str:
    """Parse the HTML document title, returning fallback when blank."""
    parser = _TitleParser()
    parser.feed(raw_html)
    parser.close()
    return parser.title or fallback


def _is_candidate_dir(dir_name: str) -> bool:
    """Return whether a top-level directory name is a textbook candidate."""
    excluded_casefolded = {name.casefold() for name in EXCLUDED_DIRS}
    return bool(
        dir_name
        and not dir_name.startswith((".", "_"))
        and dir_name.casefold() not in excluded_casefolded
    )


def _normalize_slug(stem: str) -> str:
    """Normalise separators and case for stem-to-thumbnail matching."""
    return _SLUG_SPLIT_RE.sub("-", stem.strip()).casefold()


def select_thumbnail(
    html_path: Path,
    jpeg_files: Sequence[Path],
) -> Path | None:
    """Choose the best matching JPEG thumbnail for a textbook HTML file."""
    if not jpeg_files:
        return None
    if len(jpeg_files) == 1:
        return jpeg_files[0]

    ordered = sorted(jpeg_files, key=lambda path: path.name.casefold())
    exact_stem = html_path.stem.casefold()
    normalized_stem = _normalize_slug(html_path.stem)
    dir_slug = _normalize_slug(html_path.parent.name)
    matchers: tuple[Callable[[Path], bool], ...] = (
        lambda p: p.stem.casefold() == exact_stem,
        lambda p: _normalize_slug(p.stem) == normalized_stem,
        lambda p: _normalize_slug(p.stem) == dir_slug,
    )
    return next(
        (path for matches in matchers for path in ordered if matches(path)),
        None,
    )


def plan_site(
    editions: Sequence[TextbookEdition],
    *,
    root_dir: Path,
    reserved_names: frozenset[str] = RESERVED_FILENAMES,
    allow_empty: bool = False,
) -> tuple[TextbookEdition, ...] | ValidationError:
    """Validate textbook editions and return a deterministically sorted plan."""
    reserved_casefolded = {name.casefold() for name in reserved_names}
    grouped: dict[str, set[Path]] = defaultdict(set)

    for edition in editions:
        asset_paths = (
            (edition.html_path, edition.thumbnail_path)
            if edition.thumbnail_path is not None
            else (edition.html_path,)
        )
        for asset_path in asset_paths:
            normalized = asset_path.name.casefold()
            if normalized in reserved_casefolded:
                return ReservedFilenameError(
                    filename=asset_path.name,
                    source_path=asset_path,
                )
            grouped[normalized].add(asset_path)

    for normalized_name, paths in sorted(grouped.items()):
        if len(paths) > 1:
            return DuplicateFilenameError(
                normalized_name=normalized_name,
                paths=tuple(sorted(paths)),
            )

    if not editions and not allow_empty:
        return EmptyLibraryError(root_dir=root_dir)

    return tuple(
        sorted(
            editions,
            key=lambda entry: (entry.title.casefold(), entry.href.casefold()),
        )
    )


@dataclass(frozen=True, slots=True)
class _SafeHtml:
    """Trusted pre-rendered HTML fragment exempt from escaping."""

    markup: str


_SEARCH_SCRIPT: _SafeHtml = _SafeHtml(
    """\
  <script>
    const searchInput = document.getElementById('book-search');
    const cards = Array.from(document.querySelectorAll('.book-card'));
    const results = document.getElementById('book-results');

    searchInput?.addEventListener('input', (event) => {
      const query = event.target.value.trim().toLowerCase();
      let visibleCount = 0;

      cards.forEach((card) => {
        const text = card.dataset.title || '';
        const match = text.includes(query);
        card.hidden = !match;
        if (match) {
          visibleCount += 1;
        }
      });

      let message = results.querySelector('.search-empty');
      if (visibleCount === 0 && cards.length > 0) {
        if (!message) {
          message = document.createElement('p');
          message.className = 'empty-state search-empty';
          message.textContent = 'No textbooks match your search.';
          results.appendChild(message);
        }
      } else if (message) {
        message.remove();
      }
    });
  </script>
"""
)


def _render_html(template: Template) -> _SafeHtml:
    """Evaluate a t-string template, escaping every untrusted interpolation."""
    parts: list[str] = []
    for item in template:
        match item:
            case str():
                parts.append(item)
            case Interpolation(value=_SafeHtml(markup=markup)):
                parts.append(markup)
            case Interpolation(value=value):
                parts.append(html.escape(str(value), quote=True))
    return _SafeHtml("".join(parts))


def _render_book_card(entry: TextbookEdition) -> _SafeHtml:
    """Render a single searchable textbook card fragment."""
    thumb_block = (
        _render_html(
            t"""\
          <div class="book-thumb-frame">
            <img class="book-thumb" src="{entry.thumbnail_href}"
                 alt="" loading="lazy" decoding="async">
          </div>
"""
        )
        if entry.thumbnail_href is not None
        else _SafeHtml("")
    )
    return _render_html(
        t"""\
      <article class="book-card" data-title="{entry.search_text}">
        <a class="book-link" href="{entry.href}">
{thumb_block}          <span class="book-title">{entry.title}</span>
        </a>
      </article>
"""
    )


def render_index_html(
    entries: Sequence[TextbookEdition],
    *,
    site_title: str = DEFAULT_SITE_TITLE,
    css_href: str = DEFAULT_CSS_HREF,
    empty_message: str = DEFAULT_EMPTY_MESSAGE,
) -> str:
    """Render the searchable index HTML document from textbook entries."""
    body_section = (
        _SafeHtml("".join(_render_book_card(entry).markup for entry in entries))
        if entries
        else _render_html(t'      <p class="empty-state">{empty_message}</p>\n')
    )
    return _render_html(
        t"""\
<!DOCTYPE html>
<html lang="en-AU">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <meta name="description"
        content="Searchable index of interactive textbook HTML files.">
  <title>{site_title}</title>
  <link rel="stylesheet" href="{css_href}">
</head>
<body>
  <main class="page">
    <header class="hero">
      <p class="eyebrow">GitHub Pages Library</p>
      <h1>{site_title}</h1>
      <p class="subtitle">Search and open available textbook HTML editions.</p>
      <label class="search-label" for="book-search">Search textbooks</label>
      <input id="book-search" type="search" placeholder="Type a title..."
             autocomplete="off">
    </header>
    <section id="book-results" class="book-grid" aria-live="polite">
{body_section}    </section>
  </main>
{_SEARCH_SCRIPT}</body>
</html>
"""
    ).markup


def _format_validation_error(error: ValidationError) -> str:
    """Format a structured validation failure for stderr reporting."""
    match error:
        case DuplicateFilenameError(normalized_name=name, paths=paths):
            details = "\n".join(f"  - {path}" for path in paths)
            return (
                "Error: duplicate filename detected for flattened "
                f"output ({name}):\n{details}"
            )
        case ReservedFilenameError(filename=name, source_path=path):
            return (
                "Error: textbook filename collides with reserved site "
                f"asset '{name}': {path}"
            )
        case EmptyLibraryError(root_dir=root_dir):
            return f"Error: no HTML textbooks found under {root_dir}"
        case _:
            assert_never(error)


def _read_html_title(html_path: Path) -> str:
    """Read an HTML file from disk and extract its document title."""
    raw_html = html_path.read_text(encoding="utf-8", errors="replace")
    return parse_html_title(raw_html, fallback=html_path.stem)


def discover_books(root_dir: Path) -> tuple[TextbookEdition, ...]:
    """Discover HTML textbooks and JPEG thumbnails in candidate directories."""
    book_dirs = sorted(
        (
            entry
            for entry in root_dir.iterdir()
            if entry.is_dir()
            and not entry.is_symlink()
            and _is_candidate_dir(entry.name)
        ),
        key=lambda entry: entry.name.casefold(),
    )
    discovered: list[TextbookEdition] = []
    for book_dir in book_dirs:
        children = sorted(
            (
                item
                for item in book_dir.iterdir()
                if item.is_file()
                and not item.is_symlink()
                and not item.name.startswith(".")
            ),
            key=lambda item: item.name.casefold(),
        )
        html_files = [item for item in children if item.suffix.casefold() == ".html"]
        jpeg_files = [
            item for item in children if item.suffix.casefold() in JPEG_SUFFIXES
        ]
        for html_file in html_files:
            discovered.append(
                TextbookEdition(
                    html_path=html_file,
                    title=_read_html_title(html_file),
                    thumbnail_path=select_thumbnail(html_file, jpeg_files),
                )
            )
    return tuple(discovered)


def _write_thumbnail(
    source_path: Path,
    dest_path: Path,
    *,
    max_width: int = THUMBNAIL_MAX_WIDTH,
    quality: int = THUMBNAIL_QUALITY,
) -> None:
    """Resize and re-encode a JPEG cover thumbnail for the index page."""
    with Image.open(source_path) as raw_image:
        transposed = ImageOps.exif_transpose(raw_image)
        image = transposed.convert("RGB") if transposed.mode != "RGB" else transposed
        if image.width > max_width:
            image.thumbnail(
                (max_width, image.height),
                resample=Image.Resampling.LANCZOS,
            )
        image.save(dest_path, format="JPEG", quality=quality, optimize=True)


def _format_edition_progress(edition: TextbookEdition) -> str:
    """Format a per-textbook progress message for build output."""
    thumbnail_info = (
        f"thumbnail: {edition.thumbnail_path.name}"
        if edition.thumbnail_path is not None
        else "no thumbnail"
    )
    return f"Processing: {edition.title} ({edition.html_path.name}, {thumbnail_info})"


def _format_build_summary(count: int, output_dir: Path) -> str:
    """Format the final summary line after atomic publication."""
    noun = "textbook" if count == 1 else "textbooks"
    return f"Built {count} {noun} in {output_dir}"


def _write_site(
    editions: Sequence[TextbookEdition],
    config: BuildConfig,
    output_dir: Path,
    *,
    on_progress: Callable[[str], None] | None = None,
) -> None:
    """Materialise flattened HTML, JPEG thumbnails, CSS, and index page."""
    output_dir.mkdir(parents=True, exist_ok=True)
    copied_thumbnails: set[Path] = set()
    for edition in editions:
        if on_progress is not None:
            on_progress(_format_edition_progress(edition))
        shutil.copy2(edition.html_path, output_dir / edition.html_path.name)
        if (
            edition.thumbnail_path is not None
            and edition.thumbnail_path not in copied_thumbnails
        ):
            _write_thumbnail(
                edition.thumbnail_path,
                output_dir / edition.thumbnail_path.name,
            )
            copied_thumbnails.add(edition.thumbnail_path)
    shutil.copy2(config.style_path, output_dir / "public.css")
    index_html = render_index_html(
        editions,
        site_title=config.site_title,
        css_href=config.css_href,
    )
    (output_dir / "index.html").write_text(index_html, encoding="utf-8")


def publish_site(
    editions: Sequence[TextbookEdition],
    config: BuildConfig,
    *,
    on_progress: Callable[[str], None] | None = None,
) -> None:
    """Stage site output in a temporary directory and replace output atomically."""
    if config.output_dir.resolve() == config.root_dir.resolve():
        raise ValueError(
            f"output directory must differ from root directory: {config.output_dir}"
        )

    config.output_dir.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        dir=config.output_dir.parent,
        prefix=".public-stage.",
    ) as stage_root:
        stage_path = Path(stage_root)
        staged_output = stage_path / (config.output_dir.name or "public")
        _write_site(editions, config, staged_output, on_progress=on_progress)

        backup_dir = stage_path / "previous"
        had_existing = config.output_dir.exists() or config.output_dir.is_symlink()
        if had_existing:
            config.output_dir.rename(backup_dir)
        try:
            staged_output.rename(config.output_dir)
        except OSError:
            if (
                had_existing
                and backup_dir.exists()
                and not config.output_dir.exists()
                and not config.output_dir.is_symlink()
            ):
                backup_dir.rename(config.output_dir)
            raise
    if on_progress is not None:
        on_progress(_format_build_summary(len(editions), config.output_dir))


def _parse_args(argv: Sequence[str] | None = None) -> BuildConfig:
    """Parse command-line options into an immutable BuildConfig."""
    parser = argparse.ArgumentParser(
        description="Flatten HTML textbooks and generate a searchable index page."
    )
    parser.add_argument("--root-dir", default=DEFAULT_ROOT_DIR, type=Path)
    parser.add_argument("--output-dir", default=None, type=Path)
    parser.add_argument("--style", default=None, type=Path)
    parser.add_argument("--css-href", default=DEFAULT_CSS_HREF)
    parser.add_argument("--site-title", default=DEFAULT_SITE_TITLE)
    parser.add_argument("--allow-empty", action="store_true")
    namespace = parser.parse_args(argv)
    root_dir: Path = namespace.root_dir
    output_dir: Path = (
        namespace.output_dir
        if namespace.output_dir is not None
        else root_dir / "public"
    )
    style_path: Path = (
        namespace.style if namespace.style is not None else root_dir / "public.css"
    )
    css_href: str = namespace.css_href
    site_title: str = namespace.site_title
    allow_empty: bool = namespace.allow_empty
    return BuildConfig(
        root_dir=root_dir,
        output_dir=output_dir,
        style_path=style_path,
        css_href=css_href,
        site_title=site_title,
        allow_empty=allow_empty,
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Run validation, flattening, and index generation from CLI arguments."""
    config = _parse_args(argv)
    required_paths = (
        (config.root_dir.is_dir(), f"root directory does not exist: {config.root_dir}"),
        (
            config.style_path.is_file(),
            f"stylesheet file does not exist: {config.style_path}",
        ),
        (
            config.output_dir.resolve() != config.root_dir.resolve(),
            f"output directory must differ from root directory: {config.output_dir}",
        ),
    )
    for valid, message in required_paths:
        if not valid:
            print(f"Error: {message}", file=sys.stderr)
            return 1

    candidates = discover_books(config.root_dir)
    match plan_site(
        candidates,
        root_dir=config.root_dir,
        allow_empty=config.allow_empty,
    ):
        case (
            DuplicateFilenameError()
            | ReservedFilenameError()
            | EmptyLibraryError() as validation_error
        ):
            print(_format_validation_error(validation_error), file=sys.stderr)
            return 1
        case editions:
            publish_site(editions, config, on_progress=print)
            return 0


if __name__ == "__main__":
    raise SystemExit(main())
